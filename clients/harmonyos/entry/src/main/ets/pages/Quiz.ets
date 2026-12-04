import { router } from '@kit.ArkUI';
import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import {
  Goal,
  QuizGenerateRequest,
  QuizGenerateResponse,
  QuizQuestion,
  QuizResult,
  QuizSubmitRequest,
  QuizWrong,
  emptyQuizGenerate,
  emptyQuizResult
} from '../common/Models';
import { Theme, StateHint } from '../common/Theme';

@Entry
@Component
struct QuizPage {
  @State goalId: number = 0;
  @State stage: string = 'idle';
  @State quiz: QuizGenerateResponse = emptyQuizGenerate();
  @State result: QuizResult = emptyQuizResult();
  @State answers: number[] = [];
  @State loading: boolean = false;
  @State submitting: boolean = false;
  @State error: string = '';

  aboutToAppear(): void {
    this.resolveGoal();
  }

  async resolveGoal(): Promise<void> {
    this.goalId = await this.resolveGoalId();
  }

  async resolveGoalId(): Promise<number> {
    let goalId: number = Store.getCurrentGoalId();
    if (goalId > 0) {
      return goalId;
    }
    const goals: Goal[] = await ApiClient.get<Goal[]>('/goals');
    if (goals.length > 0) {
      goalId = goals[0].id;
      await Store.setCurrentGoalId(goalId);
    }
    return goalId;
  }

  async generateQuiz(): Promise<void> {
    if (this.goalId === 0) {
      this.goalId = await this.resolveGoalId();
    }
    if (this.goalId === 0) {
      this.error = '还没有考试目标，请先在 Web 端创建目标。';
      return;
    }
    this.loading = true;
    this.error = '';
    this.stage = 'idle';
    try {
      const request: QuizGenerateRequest = { kp_id: null, count: 3 };
      const response: QuizGenerateResponse = await ApiClient.post<QuizGenerateResponse>(
        '/goals/' + this.goalId + '/quiz/generate',
        request
      );
      if (response.questions.length === 0) {
        this.error = '本次没有生成题目，请稍后重试或先在 Web 端导入资料。';
        this.loading = false;
        return;
      }
      this.quiz = response;
      const answerList: number[] = [];
      for (let i = 0; i < response.questions.length; i++) {
        answerList.push(-1);
      }
      this.answers = answerList;
      this.result = emptyQuizResult();
      this.stage = 'answering';
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '生成题目失败';
    } finally {
      this.loading = false;
    }
  }

  selectAnswer(questionIndex: number, optionIndex: number): void {
    const next: number[] = [];
    for (let i = 0; i < this.answers.length; i++) {
      next.push(this.answers[i]);
    }
    next[questionIndex] = optionIndex;
    this.answers = next;
  }

  allAnswered(): boolean {
    if (this.answers.length !== this.quiz.questions.length) {
      return false;
    }
    for (let i = 0; i < this.answers.length; i++) {
      if (this.answers[i] < 0) {
        return false;
      }
    }
    return true;
  }

  async submitQuiz(): Promise<void> {
    if (!this.allAnswered()) {
      this.error = '还有题目未作答，请先完成全部题目。';
      return;
    }
    this.submitting = true;
    this.error = '';
    try {
      const request: QuizSubmitRequest = {
        quiz_id: this.quiz.quiz_id,
        answers: this.answers
      };
      const response: QuizResult = await ApiClient.post<QuizResult>(
        '/goals/' + this.goalId + '/quiz/submit',
        request
      );
      this.result = response;
      this.stage = 'result';
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '提交失败';
    } finally {
      this.submitting = false;
    }
  }

  resetQuiz(): void {
    this.stage = 'idle';
    this.quiz = emptyQuizGenerate();
    this.result = emptyQuizResult();
    this.answers = [];
    this.error = '';
  }

  materialText(question: QuizQuestion): string {
    if (question.material !== undefined && question.material !== null) {
      const content = question.material.content;
      if (content !== undefined && content !== null && content.length > 0) {
        return content;
      }
      const script = question.material.audio_script;
      if (script !== undefined && script !== null && script.length > 0) {
        return script;
      }
    }
    return '';
  }

  optionLetter(index: number): string {
    return String.fromCharCode(65 + index);
  }

  @Builder
  QuestionCard(question: QuizQuestion) {
    Column({ space: 10 }) {
      Row({ space: 8 }) {
        Text('第 ' + (question.index + 1) + ' 题')
          .fontSize(12)
          .fontColor(Theme.primary)
        if (question.kp_name !== undefined) {
          Text(question.kp_name)
            .fontSize(11)
            .fontColor(Theme.subText)
        }
        Blank()
        if (question.difficulty !== undefined) {
          Text('难度 ' + question.difficulty)
            .fontSize(11)
            .fontColor(Theme.subText)
        }
      }
      .width('100%')

      if (this.materialText(question).length > 0) {
        Text(this.materialText(question))
          .fontSize(12)
          .fontColor(Theme.subText)
          .width('100%')
          .padding(10)
          .backgroundColor(Theme.bg)
          .borderRadius(8)
          .lineHeight(18)
      }

      Text(question.question)
        .fontSize(15)
        .fontColor(Theme.text)
        .width('100%')
        .lineHeight(22)

      ForEach(question.options, (option: string, index: number) => {
        Row({ space: 10 }) {
          Text(this.optionLetter(index))
            .fontSize(13)
            .fontColor(this.answers[question.index] === index ? Theme.primary : Theme.subText)
            .width(24)
            .height(24)
            .textAlign(TextAlign.Center)
            .backgroundColor(this.answers[question.index] === index ? Theme.primaryLight : Theme.bg)
            .borderRadius(12)
          Text(option)
            .fontSize(14)
            .fontColor(Theme.text)
            .layoutWeight(1)
        }
        .width('100%')
        .padding(10)
        .backgroundColor(this.answers[question.index] === index ? Theme.primaryLight : Theme.card)
        .borderRadius(10)
        .border({
          width: 1,
          color: this.answers[question.index] === index ? Theme.primary : Theme.border
        })
        .onClick(() => {
          this.selectAnswer(question.index, index);
        })
      }, (option: string, index: number) => question.index + '-' + index)
    }
    .width('100%')
    .padding(14)
    .backgroundColor(Theme.card)
    .borderRadius(14)
    .margin({ bottom: 12 })
  }

  @Builder
  WrongCard(item: QuizWrong) {
    Column({ space: 8 }) {
      Row() {
        Text(item.category_label)
          .fontSize(11)
          .fontColor(Theme.danger)
          .padding({ left: 8, right: 8, top: 2, bottom: 2 })
          .backgroundColor('#FDECEC')
          .borderRadius(6)
        Blank()
        Text('第 ' + (item.index + 1) + ' 题')
          .fontSize(11)
          .fontColor(Theme.subText)
      }
      .width('100%')

      Text(item.question)
        .fontSize(14)
        .fontColor(Theme.text)
        .width('100%')
        .lineHeight(20)

      Text('你的选择：' + item.chosen)
        .fontSize(12)
        .fontColor(Theme.danger)
        .width('100%')
      Text('正确答案：' + item.correct)
        .fontSize(12)
        .fontColor(Theme.success)
        .width('100%')

      if (item.explanation !== undefined && item.explanation !== null && item.explanation.length > 0) {
        Text('解析：' + item.explanation)
          .fontSize(12)
          .fontColor(Theme.subText)
          .width('100%')
          .lineHeight(19)
      }
      if (item.misconception !== undefined && item.misconception !== null && item.misconception.length > 0) {
        Text('常见误区：' + item.misconception)
          .fontSize(12)
          .fontColor(Theme.warning)
          .width('100%')
          .lineHeight(19)
      }
    }
    .width('100%')
    .padding(14)
    .backgroundColor(Theme.card)
    .borderRadius(14)
    .margin({ bottom: 10 })
  }

  build() {
    Column() {
      Row() {
        Text('返回')
          .fontSize(14)
          .fontColor(Theme.primary)
          .padding({ left: 16, right: 16, top: 8, bottom: 4 })
          .onClick(() => {
            router.back();
          })
      }
      .width('100%')

      Column() {
      if (this.loading) {
        StateHint({ loading: true, message: '正在生成随堂测…' })
      } else if (this.error.length > 0 && this.stage === 'idle') {
        Column({ space: 12 }) {
          StateHint({ message: this.error, isError: true })
          Button('重试')
            .height(40)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.generateQuiz();
            })
        }
        .width('100%')
        .padding(24)
      } else if (this.stage === 'idle') {
        Column({ space: 16 }) {
          Text('随堂测')
            .fontSize(23)
            .fontWeight(FontWeight.Bold)
            .fontColor(Theme.text)
          Text('从当前知识点生成 3 道题，提交后查看得分、错因与解析。')
            .fontSize(13)
            .fontColor(Theme.subText)
            .textAlign(TextAlign.Center)
          Button('生成随堂测')
            .width('80%')
            .height(48)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.generateQuiz();
            })
        }
        .width('100%')
        .height('100%')
        .padding(28)
        .justifyContent(FlexAlign.Center)
        .alignItems(HorizontalAlign.Center)
      } else if (this.stage === 'answering') {
        Scroll() {
          Column() {
            Row() {
              Text('随堂测')
                .fontSize(22)
                .fontWeight(FontWeight.Bold)
                .fontColor(Theme.text)
                .layoutWeight(1)
              Text('重新生成')
                .fontSize(13)
                .fontColor(Theme.primary)
                .onClick(() => {
                  this.generateQuiz();
                })
            }
            .width('100%')
            .margin({ bottom: 14 })

            if (this.error.length > 0) {
              Text(this.error)
                .fontSize(12)
                .fontColor(Theme.danger)
                .width('100%')
                .padding(10)
                .backgroundColor('#FDECEC')
                .borderRadius(10)
                .margin({ bottom: 10 })
            }

            ForEach(this.quiz.questions, (question: QuizQuestion) => {
              this.QuestionCard(question)
            }, (question: QuizQuestion) => '' + question.index)

            Button(this.submitting ? '提交中…' : '提交答案')
              .width('100%')
              .height(48)
              .backgroundColor(Theme.primary)
              .fontColor('#FFFFFF')
              .enabled(!this.submitting)
              .onClick(() => {
                this.submitQuiz();
              })
          }
          .padding({ left: 16, right: 16, top: 16, bottom: 80 })
          .width('100%')
        }
        .width('100%')
        .height('100%')
        .scrollBar(BarState.Off)
      } else {
        Scroll() {
          Column() {
            Row() {
              Text('测验结果')
                .fontSize(22)
                .fontWeight(FontWeight.Bold)
                .fontColor(Theme.text)
                .layoutWeight(1)
              Text('再测一次')
                .fontSize(13)
                .fontColor(Theme.primary)
                .onClick(() => {
                  this.generateQuiz();
                })
            }
            .width('100%')
            .margin({ bottom: 14 })

            Column({ space: 6 }) {
              Text('' + this.result.score + ' 分')
                .fontSize(38)
                .fontWeight(FontWeight.Bold)
                .fontColor(this.result.score >= 80 ? Theme.success : Theme.primary)
              Text('答对 ' + this.result.correct + ' / ' + this.result.total + ' 题')
                .fontSize(13)
                .fontColor(Theme.subText)
            }
            .width('100%')
            .padding(20)
            .backgroundColor(Theme.card)
            .borderRadius(18)
            .alignItems(HorizontalAlign.Center)
            .margin({ bottom: 14 })

            if (this.result.wrong.length === 0) {
              Text('全部答对，保持这个状态。')
                .fontSize(14)
                .fontColor(Theme.success)
                .width('100%')
                .padding(16)
                .backgroundColor(Theme.card)
                .borderRadius(14)
                .margin({ bottom: 12 })
            } else {
              Text('错题解析')
                .fontSize(15)
                .fontWeight(FontWeight.Medium)
                .fontColor(Theme.text)
                .width('100%')
                .margin({ bottom: 10 })
              ForEach(this.result.wrong, (item: QuizWrong) => {
                this.WrongCard(item)
              }, (item: QuizWrong) => '' + item.index)
            }

            Button('返回')
              .width('100%')
              .height(44)
              .backgroundColor(Theme.card)
              .fontColor(Theme.primary)
              .border({ width: 1, color: Theme.border })
              .onClick(() => {
                this.resetQuiz();
              })
          }
          .padding({ left: 16, right: 16, top: 16, bottom: 80 })
          .width('100%')
        }
        .width('100%')
        .height('100%')
        .scrollBar(BarState.Off)
      }
      }
      .width('100%')
      .layoutWeight(1)
    }
    .width('100%')
    .height('100%')
    .justifyContent(FlexAlign.Start)
    .backgroundColor(Theme.bg)
  }
}