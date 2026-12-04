import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import {
  MasteryItem,
  Mistake,
  QuizGenerateRequest,
  QuizGenerateResponse,
  QuizQuestion,
  QuizResult,
  QuizSubmitRequest,
  QuizWrong,
  emptyQuizResult
} from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Component
export struct PracticePage {
  @StorageProp('currentGoalId') @Watch('onGoalChanged') goalId: number = 0;
  @State mistakes: Mistake[] = [];
  @State mastery: MasteryItem[] = [];
  @State loading: boolean = true;
  @State error: string = '';

  @State questions: QuizQuestion[] = [];
  @State quizId: string = '';
  @State selected: number[] = [];
  @State generating: boolean = false;
  @State submitting: boolean = false;
  @State quizError: string = '';
  @State hasResult: boolean = false;
  @State result: QuizResult = emptyQuizResult();

  aboutToAppear(): void {
    this.loadBasics();
  }

  private onGoalChanged(): void {
    this.resetQuiz();
    this.loadBasics();
  }

  private resetQuiz(): void {
    this.questions = [];
    this.quizId = '';
    this.selected = [];
    this.hasResult = false;
    this.result = emptyQuizResult();
    this.quizError = '';
  }

  private async loadBasics(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      await Store.ensureReady();
      const gid: number = Store.getCurrentGoalId();
      if (gid <= 0) {
        this.mistakes = [];
        this.mastery = [];
        this.loading = false;
        return;
      }
      const mistakeList: Mistake[] = await ApiClient.get<Mistake[]>(
        '/goals/' + gid + '/mistakes?limit=50'
      );
      const masteryList: MasteryItem[] = await ApiClient.get<MasteryItem[]>(
        '/goals/' + gid + '/mastery'
      );
      const sorted: MasteryItem[] = masteryList.slice();
      sorted.sort((a: MasteryItem, b: MasteryItem): number => {
        if (a.value > b.value) {
          return -1;
        }
        if (a.value < b.value) {
          return 1;
        }
        return 0;
      });
      this.mistakes = mistakeList;
      this.mastery = sorted;
    } catch (err) {
      this.error = (err as ApiError).message;
    } finally {
      this.loading = false;
    }
  }

  private async generateQuiz(): Promise<void> {
    const gid: number = Store.getCurrentGoalId();
    if (gid <= 0) {
      this.quizError = '请先创建学习目标';
      return;
    }
    this.generating = true;
    this.quizError = '';
    this.hasResult = false;
    try {
      const request: QuizGenerateRequest = {
        kp_id: null,
        count: 3
      };
      const response: QuizGenerateResponse = await ApiClient.post<QuizGenerateResponse>(
        '/goals/' + gid + '/quiz/generate',
        request
      );
      const selections: number[] = [];
      for (let i = 0; i < response.questions.length; i++) {
        selections.push(-1);
      }
      this.quizId = response.quiz_id;
      this.questions = response.questions;
      this.selected = selections;
    } catch (err) {
      this.quizError = (err as ApiError).message;
    } finally {
      this.generating = false;
    }
  }

  private selectOption(questionIndex: number, optionIndex: number): void {
    if (questionIndex < 0 || questionIndex >= this.selected.length) {
      return;
    }
    const next: number[] = this.selected.slice();
    next[questionIndex] = optionIndex;
    this.selected = next;
  }

  private allAnswered(): boolean {
    if (this.questions.length === 0) {
      return false;
    }
    for (let i = 0; i < this.selected.length; i++) {
      if (this.selected[i] < 0) {
        return false;
      }
    }
    return this.selected.length === this.questions.length;
  }

  private async submitQuiz(): Promise<void> {
    const gid: number = Store.getCurrentGoalId();
    if (gid <= 0 || this.quizId.length === 0) {
      return;
    }
    if (!this.allAnswered()) {
      this.quizError = '还有题目没有作答，请先选择答案';
      return;
    }
    this.submitting = true;
    this.quizError = '';
    try {
      const request: QuizSubmitRequest = {
        quiz_id: this.quizId,
        answers: this.selected.slice()
      };
      const response: QuizResult = await ApiClient.post<QuizResult>(
        '/goals/' + gid + '/quiz/submit',
        request
      );
      this.result = response;
      this.hasResult = true;
    } catch (err) {
      this.quizError = (err as ApiError).message;
    } finally {
      this.submitting = false;
    }
  }

  private letter(index: number): string {
    const letters: string[] = ['A', 'B', 'C', 'D', 'E', 'F'];
    if (index >= 0 && index < letters.length) {
      return letters[index];
    }
    return '';
  }

  private percent(value: number): string {
    return Math.round(value * 100) + '%';
  }

  @Builder
  private SectionTitle(title: string, subtitle: string) {
    Column({ space: 3 }) {
      Text(title)
        .fontSize(17)
        .fontWeight(FontWeight.Medium)
        .fontColor(Theme.text)
      Text(subtitle)
        .fontSize(12)
        .fontColor(Theme.subText)
    }
    .width('100%')
    .alignItems(HorizontalAlign.Start)
    .margin({ top: 6, bottom: 8 })
  }

  @Builder
  private EmptyBox(message: string) {
    Text(message)
      .fontSize(13)
      .fontColor(Theme.subText)
      .textAlign(TextAlign.Center)
      .width('100%')
      .padding(16)
      .backgroundColor(Theme.card)
      .borderRadius(12)
      .border({ width: 1, color: Theme.border })
  }

  @Builder
  private MistakeCard(mistake: Mistake) {
    Column({ space: 6 }) {
      Row() {
        Text(mistake.category_label)
          .fontSize(11)
          .fontColor(Theme.warning)
          .padding({ left: 8, right: 8, top: 3, bottom: 3 })
          .backgroundColor(Theme.bg)
          .borderRadius(8)
        Text(mistake.kp_name !== undefined ? mistake.kp_name : '')
          .fontSize(11)
          .fontColor(Theme.subText)
          .layoutWeight(1)
          .textAlign(TextAlign.End)
      }
      .width('100%')

      Text(mistake.question)
        .fontSize(14)
        .fontColor(Theme.text)
        .maxLines(3)
        .textOverflow({ overflow: TextOverflow.Ellipsis })
        .width('100%')
      Text(mistake.suggestion)
        .fontSize(12)
        .fontColor(Theme.subText)
        .maxLines(2)
        .textOverflow({ overflow: TextOverflow.Ellipsis })
        .width('100%')
    }
    .width('100%')
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .border({ width: 1, color: Theme.border })
    .margin({ bottom: 8 })
  }

  @Builder
  private MasteryRow(item: MasteryItem) {
    Column({ space: 5 }) {
      Row() {
        Text(item.kp_name)
          .fontSize(13)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(this.percent(item.value))
          .fontSize(12)
          .fontColor(Theme.primary)
      }
      .width('100%')
      Progress({ value: Math.round(item.value * 100), total: 100, type: ProgressType.Linear })
        .width('100%')
        .height(6)
        .color(Theme.primary)
        .backgroundColor(Theme.bg)
    }
    .width('100%')
    .margin({ bottom: 10 })
  }

  @Builder
  private QuestionCard(question: QuizQuestion, questionIndex: number) {
    Column({ space: 8 }) {
      Text((questionIndex + 1) + '. ' + question.question)
        .fontSize(15)
        .fontColor(Theme.text)
        .width('100%')
        .lineHeight(22)

      ForEach(question.options, (option: string, optionIndex: number) => {
        Row({ space: 8 }) {
          Text(this.letter(optionIndex))
            .fontSize(12)
            .fontColor(this.selected.length > questionIndex && this.selected[questionIndex] === optionIndex ? '#FFFFFF' : Theme.primary)
            .width(22)
            .height(22)
            .textAlign(TextAlign.Center)
            .backgroundColor(this.selected.length > questionIndex && this.selected[questionIndex] === optionIndex ? Theme.primary : Theme.primaryLight)
            .borderRadius(11)
          Text(option)
            .fontSize(14)
            .fontColor(Theme.text)
            .layoutWeight(1)
        }
        .width('100%')
        .padding(10)
        .backgroundColor(this.selected.length > questionIndex && this.selected[questionIndex] === optionIndex ? Theme.primaryLight : Theme.card)
        .borderRadius(10)
        .border({ width: 1, color: this.selected.length > questionIndex && this.selected[questionIndex] === optionIndex ? Theme.primary : Theme.border })
        .onClick(() => {
          this.selectOption(questionIndex, optionIndex);
        })
      }, (option: string, optionIndex: number): string => questionIndex + '-' + optionIndex)
    }
    .width('100%')
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .border({ width: 1, color: Theme.border })
    .margin({ bottom: 10 })
  }

  @Builder
  private WrongCard(wrong: QuizWrong) {
    Column({ space: 6 }) {
      Row() {
        Text('第 ' + (wrong.index + 1) + ' 题')
          .fontSize(12)
          .fontColor(Theme.danger)
        Text(wrong.category_label)
          .fontSize(11)
          .fontColor(Theme.warning)
          .padding({ left: 8, right: 8, top: 2, bottom: 2 })
          .backgroundColor(Theme.bg)
          .borderRadius(8)
          .margin({ left: 8 })
      }
      .width('100%')

      Text(wrong.question)
        .fontSize(14)
        .fontColor(Theme.text)
        .width('100%')
      Text('你的答案：' + wrong.chosen + '　正确答案：' + wrong.correct)
        .fontSize(12)
        .fontColor(Theme.subText)
        .width('100%')
      Text('解析：' + wrong.explanation)
        .fontSize(13)
        .fontColor(Theme.text)
        .width('100%')
        .lineHeight(20)
      if (wrong.misconception !== undefined && wrong.misconception !== null && wrong.misconception.length > 0) {
        Text('易错点：' + wrong.misconception)
          .fontSize(12)
          .fontColor(Theme.warning)
          .width('100%')
          .lineHeight(19)
      }
    }
    .width('100%')
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .border({ width: 1, color: Theme.border })
    .margin({ bottom: 8 })
  }

  build() {
    Column() {
      if (this.loading) {
        StateHint({ loading: true, message: '加载错题与掌握度…' })
      } else if (this.error.length > 0) {
        Column({ space: 12 }) {
          Text('练习数据加载失败')
            .fontSize(16)
            .fontColor(Theme.text)
          Text(this.error)
            .fontSize(13)
            .fontColor(Theme.danger)
            .textAlign(TextAlign.Center)
          Button('重试')
            .height(38)
            .fontSize(14)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadBasics();
            })
        }
        .width('100%')
        .layoutWeight(1)
        .padding(32)
        .justifyContent(FlexAlign.Center)
      } else if (this.goalId <= 0) {
        Column({ space: 10 }) {
          Text('还没有学习目标')
            .fontSize(16)
            .fontColor(Theme.text)
          Text('请先在 Web 端创建目标，再回来练习。')
            .fontSize(13)
            .fontColor(Theme.subText)
            .textAlign(TextAlign.Center)
          Button('刷新')
            .height(36)
            .fontSize(13)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadBasics();
            })
        }
        .width('100%')
        .layoutWeight(1)
        .padding(32)
        .justifyContent(FlexAlign.Center)
      } else {
        Scroll() {
          Column() {
            Row() {
              Column({ space: 4 }) {
                Text('练习')
                  .fontSize(24)
                  .fontWeight(FontWeight.Bold)
                  .fontColor(Theme.text)
                Text('错题回顾 · 掌握度 · 随堂测')
                  .fontSize(12)
                  .fontColor(Theme.subText)
              }
              .alignItems(HorizontalAlign.Start)
              .layoutWeight(1)

              Text('刷新')
                .fontSize(13)
                .fontColor(Theme.primary)
                .padding(8)
                .onClick(() => {
                  this.loadBasics();
                })
            }
            .width('100%')
            .margin({ bottom: 8 })

            this.SectionTitle('错题回顾', '共 ' + this.mistakes.length + ' 道（最近 50 道）')
            if (this.mistakes.length === 0) {
              this.EmptyBox('还没有错题，做完随堂测后错题会自动沉淀到这里。')
            } else {
              ForEach(this.mistakes, (mistake: Mistake) => {
                this.MistakeCard(mistake)
              }, (mistake: Mistake): string => mistake.id.toString())
            }

            this.SectionTitle('知识点掌握度', '数值越高说明越熟练')
            if (this.mastery.length === 0) {
              this.EmptyBox('暂无掌握度数据，先完成一些学习任务吧。')
            } else {
              ForEach(this.mastery, (item: MasteryItem) => {
                this.MasteryRow(item)
              }, (item: MasteryItem): string => item.kp_id.toString())
            }

            this.SectionTitle('随堂测', '每次生成 3 道题，提交后查看得分与解析')
            if (this.hasResult) {
              Column({ space: 8 }) {
                Text('本次得分')
                  .fontSize(12)
                  .fontColor('#FFFFFF')
                Text(this.result.score + ' 分')
                  .fontSize(30)
                  .fontWeight(FontWeight.Bold)
                  .fontColor('#FFFFFF')
                Text('答对 ' + this.result.correct + ' / ' + this.result.total + ' 题')
                  .fontSize(12)
                  .fontColor('#E8F0FF')
              }
              .width('100%')
              .padding(16)
              .backgroundColor(this.result.score >= 60 ? Theme.success : Theme.warning)
              .borderRadius(14)
              .alignItems(HorizontalAlign.Start)
              .margin({ bottom: 12 })

              if (this.result.wrong.length === 0) {
                Text('全部答对，继续保持！')
                  .fontSize(13)
                  .fontColor(Theme.success)
                  .width('100%')
                  .padding(12)
              } else {
                Text('错题解析')
                  .fontSize(15)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(Theme.text)
                  .width('100%')
                  .margin({ bottom: 8 })
                ForEach(this.result.wrong, (wrong: QuizWrong) => {
                  this.WrongCard(wrong)
                }, (wrong: QuizWrong): string => wrong.index.toString())
              }
            }

            if (this.questions.length === 0) {
              Button(this.generating ? '生成中…' : '生成 3 道练习题')
                .width('100%')
                .height(46)
                .fontSize(15)
                .backgroundColor(Theme.primary)
                .fontColor('#FFFFFF')
                .borderRadius(12)
                .enabled(!this.generating)
                .onClick(() => {
                  this.generateQuiz();
                })
            } else {
              ForEach(this.questions, (question: QuizQuestion, questionIndex: number) => {
                this.QuestionCard(question, questionIndex)
              }, (question: QuizQuestion, questionIndex: number): string => questionIndex + '-' + question.index)

              if (this.quizError.length > 0) {
                Text(this.quizError)
                  .fontSize(12)
                  .fontColor(Theme.danger)
                  .width('100%')
                  .margin({ bottom: 8 })
              }

              Button(this.submitting ? '提交中…' : '提交答案')
                .width('100%')
                .height(46)
                .fontSize(15)
                .backgroundColor(Theme.primary)
                .fontColor('#FFFFFF')
                .borderRadius(12)
                .enabled(!this.submitting)
                .onClick(() => {
                  this.submitQuiz();
                })

              Button('重新出题')
                .width('100%')
                .height(42)
                .fontSize(14)
                .backgroundColor(Theme.card)
                .fontColor(Theme.primary)
                .borderRadius(12)
                .border({ width: 1, color: Theme.border })
                .margin({ top: 8 })
                .onClick(() => {
                  this.resetQuiz();
                  this.generateQuiz();
                })
            }
          }
          .width('100%')
          .padding({ left: 16, right: 16, top: 16, bottom: 24 })
          .alignItems(HorizontalAlign.Start)
        }
        .width('100%')
        .layoutWeight(1)
        .scrollBar(BarState.Off)
      }
    }
    .width('100%')
    .height('100%')
    .backgroundColor(Theme.bg)
  }
}