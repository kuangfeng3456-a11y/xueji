import { router } from '@kit.ArkUI';
import { ApiClient, ApiError } from '../common/ApiClient';
import {
  EvalRun,
  EvalRunsResponse,
  EvalRunResult,
  EvalCase,
  SyntheticRequest,
  SyntheticResponse,
  SyntheticStudent,
  emptyEvalRunResult,
  emptySynthetic
} from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Entry
@Component
struct EvalCenterPage {
  onBack: () => void = () => {
    router.back();
  };

  @State runs: EvalRun[] = [];
  @State result: EvalRunResult = emptyEvalRunResult();
  @State synthetic: SyntheticResponse = emptySynthetic();
  @State loading: boolean = true;
  @State running: boolean = false;
  @State synthesizing: boolean = false;
  @State hasResult: boolean = false;
  @State hasSynthetic: boolean = false;
  @State error: string = '';

  aboutToAppear(): void {
    this.loadRuns();
  }

  async loadRuns(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      const response: EvalRunsResponse = await ApiClient.get<EvalRunsResponse>('/eval/runs');
      this.runs = response.runs;
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '加载失败';
    } finally {
      this.loading = false;
    }
  }

  async runEval(): Promise<void> {
    this.running = true;
    this.error = '';
    try {
      const response: EvalRunResult = await ApiClient.post<EvalRunResult>('/eval/run?limit=6');
      this.result = response;
      this.hasResult = true;
      await this.loadRuns();
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '评测失败';
    } finally {
      this.running = false;
    }
  }

  async runSynthetic(): Promise<void> {
    this.synthesizing = true;
    this.error = '';
    try {
      const request: SyntheticRequest = { count: 10, seed: 42 };
      const response: SyntheticResponse = await ApiClient.post<SyntheticResponse>(
        '/eval/synthetic-students',
        request
      );
      this.synthetic = response;
      this.hasSynthetic = true;
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '生成合成学员失败';
    } finally {
      this.synthesizing = false;
    }
  }

  @Builder
  RunCard(run: EvalRun) {
    Column({ space: 6 }) {
      Row() {
        Text(run.run_id)
          .fontSize(12)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(Fmt.pct(run.accuracy))
          .fontSize(14)
          .fontWeight(FontWeight.Medium)
          .fontColor(run.accuracy >= 0.8 ? Theme.success : Theme.warning)
      }
      .width('100%')
      Row() {
        Text('题数 ' + run.cases + ' · 正确 ' + run.correct + ' · 失败 ' + run.failures)
          .fontSize(11)
          .fontColor(Theme.subText)
        Blank()
        Text(run.engine)
          .fontSize(11)
          .fontColor(Theme.subText)
      }
      .width('100%')
      Row() {
        Text('平均延迟 ' + run.avg_latency_ms + 'ms')
          .fontSize(11)
          .fontColor(Theme.subText)
        Blank()
        Text(run.created_at !== undefined ? run.created_at : '')
          .fontSize(10)
          .fontColor(Theme.subText)
      }
      .width('100%')
    }
    .width('100%')
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .margin({ bottom: 8 })
  }

  @Builder
  CaseRow(item: EvalCase) {
    Column({ space: 4 }) {
      Row() {
        Text(item.subject + ' · ' + item.case_id)
          .fontSize(11)
          .fontColor(Theme.subText)
          .layoutWeight(1)
        Text(item.passed ? '通过' : '未通过')
          .fontSize(11)
          .fontColor(item.passed ? Theme.success : Theme.danger)
      }
      .width('100%')
      Text(item.question)
        .fontSize(12)
        .fontColor(Theme.text)
        .width('100%')
        .lineHeight(18)
      Text('回答：' + item.answer)
        .fontSize(11)
        .fontColor(Theme.subText)
        .width('100%')
      Text('参考：' + item.reference)
        .fontSize(11)
        .fontColor(Theme.subText)
        .width('100%')
    }
    .width('100%')
    .padding(10)
    .backgroundColor(Theme.bg)
    .borderRadius(8)
    .margin({ bottom: 6 })
  }

  @Builder
  StudentRow(item: SyntheticStudent) {
    Row() {
      Text(item.id + ' · ' + item.tier)
        .fontSize(12)
        .fontColor(Theme.text)
        .layoutWeight(1)
      Text('掌握 ' + Fmt.pct(item.mastery))
        .fontSize(11)
        .fontColor(Theme.subText)
      Text('预测 ' + Fmt.fixed(item.predicted_score, 1))
        .fontSize(11)
        .fontColor(Theme.primary)
        .margin({ left: 8 })
    }
    .width('100%')
    .padding(9)
    .backgroundColor(Theme.bg)
    .borderRadius(8)
    .margin({ bottom: 6 })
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
      if (this.loading) {
        StateHint({ loading: true, message: '正在加载评测记录…' })
      } else if (this.error.length > 0 && this.runs.length === 0 && !this.hasResult) {
        Column({ space: 12 }) {
          StateHint({ message: this.error, isError: true })
          Button('重试')
            .height(40)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadRuns();
            })
        }
        .width('100%')
        .padding(24)
      } else {
        Scroll() {
          Column() {
            Row() {
              Text('评测中心')
                .fontSize(23)
                .fontWeight(FontWeight.Bold)
                .fontColor(Theme.text)
                .layoutWeight(1)
              Text('刷新')
                .fontSize(13)
                .fontColor(Theme.primary)
                .onClick(() => {
                  this.loadRuns();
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

            Row({ space: 10 }) {
              Button(this.running ? '运行中…' : '运行评测')
                .height(44)
                .fontSize(14)
                .layoutWeight(1)
                .backgroundColor(Theme.primary)
                .fontColor('#FFFFFF')
                .enabled(!this.running)
                .onClick(() => {
                  this.runEval();
                })
              Button(this.synthesizing ? '生成中…' : '生成合成学员')
                .height(44)
                .fontSize(14)
                .layoutWeight(1)
                .backgroundColor(Theme.card)
                .fontColor(Theme.primary)
                .border({ width: 1, color: Theme.border })
                .enabled(!this.synthesizing)
                .onClick(() => {
                  this.runSynthetic();
                })
            }
            .width('100%')
            .margin({ bottom: 14 })

            if (this.hasResult) {
              Column({ space: 8 }) {
                Row() {
                  Text('本次评测')
                    .fontSize(15)
                    .fontWeight(FontWeight.Medium)
                    .fontColor(Theme.text)
                    .layoutWeight(1)
                  Text(Fmt.pct(this.result.accuracy))
                    .fontSize(20)
                    .fontWeight(FontWeight.Bold)
                    .fontColor(this.result.accuracy >= 0.8 ? Theme.success : Theme.warning)
                }
                .width('100%')
                Text('题数 ' + this.result.total + ' · 正确 ' + this.result.correct + ' · 失败 ' + this.result.failures + ' · 引擎 ' + this.result.engine)
                  .fontSize(11)
                  .fontColor(Theme.subText)
                  .width('100%')
                if (this.result.note !== undefined && this.result.note.length > 0) {
                  Text(this.result.note)
                    .fontSize(11)
                    .fontColor(Theme.warning)
                    .width('100%')
                }
                ForEach(this.result.cases, (item: EvalCase) => {
                  this.CaseRow(item)
                }, (item: EvalCase) => item.case_id)
              }
              .width('100%')
              .padding(14)
              .backgroundColor(Theme.card)
              .borderRadius(14)
              .margin({ bottom: 14 })
            }

            if (this.hasSynthetic) {
              Column({ space: 8 }) {
                Text('合成学员')
                  .fontSize(15)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(Theme.text)
                  .width('100%')
                Text('人数 ' + this.synthetic.count + ' · 平均掌握 ' + Fmt.pct(this.synthetic.avg_mastery) + ' · 平均预测分 ' + Fmt.fixed(this.synthetic.avg_predicted_score, 1))
                  .fontSize(11)
                  .fontColor(Theme.subText)
                  .width('100%')
                Text('分层：高 ' + this.synthetic.tiers.high + ' / 中 ' + this.synthetic.tiers.mid + ' / 低 ' + this.synthetic.tiers.low + ' · 种子 ' + this.synthetic.seed)
                  .fontSize(11)
                  .fontColor(Theme.subText)
                  .width('100%')
                ForEach(this.synthetic.students, (item: SyntheticStudent) => {
                  this.StudentRow(item)
                }, (item: SyntheticStudent) => item.id)
                Text(this.synthetic.note)
                  .fontSize(10)
                  .fontColor(Theme.subText)
                  .width('100%')
              }
              .width('100%')
              .padding(14)
              .backgroundColor(Theme.card)
              .borderRadius(14)
              .margin({ bottom: 14 })
            }

            Text('历史评测')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            if (this.runs.length === 0) {
              Text('还没有评测记录。点击「运行评测」生成第一条记录。')
                .fontSize(13)
                .fontColor(Theme.subText)
                .width('100%')
                .padding(16)
                .backgroundColor(Theme.card)
                .borderRadius(14)
                .margin({ bottom: 14 })
            } else {
              ForEach(this.runs, (run: EvalRun) => {
                this.RunCard(run)
              }, (run: EvalRun) => run.run_id)
            }

            Button('返回更多')
              .width('100%')
              .height(44)
              .backgroundColor(Theme.card)
              .fontColor(Theme.primary)
              .border({ width: 1, color: Theme.border })
              .onClick(() => {
                this.onBack();
              })
          }
          .padding(16)
          .width('100%')
        }
        .width('100%')
        .layoutWeight(1)
        .scrollBar(BarState.Off)
      }
    }
    .width('100%')
    .height('100%')
    .justifyContent(FlexAlign.Start)
    .backgroundColor(Theme.bg)
  }
}