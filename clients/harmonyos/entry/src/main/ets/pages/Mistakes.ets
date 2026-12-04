import { router } from '@kit.ArkUI';
import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import {
  Goal,
  Mistake,
  MistakeSummary,
  MasteryItem,
  emptyMistakeSummary
} from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Entry
@Component
struct MistakesPage {
  @State goalId: number = 0;
  @State mistakes: Mistake[] = [];
  @State mastery: MasteryItem[] = [];
  @State summary: MistakeSummary = emptyMistakeSummary();
  @State loading: boolean = true;
  @State error: string = '';

  aboutToAppear(): void {
    this.loadAll();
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

  async loadAll(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      const goalId: number = await this.resolveGoalId();
      this.goalId = goalId;
      if (goalId === 0) {
        this.mistakes = [];
        this.mastery = [];
        this.summary = emptyMistakeSummary();
        return;
      }
      const mistakes: Mistake[] = await ApiClient.get<Mistake[]>(
        '/goals/' + goalId + '/mistakes?limit=50'
      );
      const summary: MistakeSummary = await ApiClient.get<MistakeSummary>(
        '/goals/' + goalId + '/mistakes/summary'
      );
      const mastery: MasteryItem[] = await ApiClient.get<MasteryItem[]>(
        '/goals/' + goalId + '/mastery'
      );
      this.mistakes = mistakes;
      this.summary = summary;
      this.mastery = mastery;
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '加载失败';
    } finally {
      this.loading = false;
    }
  }

  @Builder
  CategoryCard(label: string, count: number) {
    Column({ space: 4 }) {
      Text('' + count)
        .fontSize(24)
        .fontWeight(FontWeight.Bold)
        .fontColor(Theme.danger)
      Text(label)
        .fontSize(12)
        .fontColor(Theme.subText)
    }
    .layoutWeight(1)
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .alignItems(HorizontalAlign.Center)
  }

  @Builder
  MasteryRow(item: MasteryItem) {
    Column({ space: 6 }) {
      Row() {
        Text(item.kp_name)
          .fontSize(13)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(Fmt.pct(item.value))
          .fontSize(12)
          .fontColor(Theme.subText)
        if (item.delta_7d !== undefined && item.delta_7d !== 0) {
          Text((item.delta_7d > 0 ? '+' : '') + Fmt.pct(item.delta_7d))
            .fontSize(11)
            .fontColor(item.delta_7d > 0 ? Theme.success : Theme.danger)
            .margin({ left: 6 })
        }
      }
      .width('100%')
      Progress({ value: item.value * 100, total: 100, type: ProgressType.Linear })
        .color(Theme.primary)
        .backgroundColor(Theme.border)
        .height(6)
    }
    .width('100%')
    .margin({ bottom: 12 })
  }

  @Builder
  MistakeCard(item: Mistake) {
    Column({ space: 8 }) {
      Row() {
        Text(item.category_label)
          .fontSize(11)
          .fontColor(Theme.danger)
          .padding({ left: 8, right: 8, top: 2, bottom: 2 })
          .backgroundColor('#FDECEC')
          .borderRadius(6)
        Blank()
        Text(item.kp_name !== undefined ? item.kp_name : '未关联知识点')
          .fontSize(11)
          .fontColor(Theme.subText)
      }
      .width('100%')

      Text(item.question)
        .fontSize(14)
        .fontColor(Theme.text)
        .width('100%')
        .lineHeight(20)

      if (item.user_answer !== undefined && item.user_answer !== null && item.user_answer.length > 0) {
        Text('你的答案：' + item.user_answer)
          .fontSize(12)
          .fontColor(Theme.subText)
          .width('100%')
      }
      if (item.correct_answer !== undefined && item.correct_answer !== null && item.correct_answer.length > 0) {
        Text('正确答案：' + item.correct_answer)
          .fontSize(12)
          .fontColor(Theme.success)
          .width('100%')
      }
      if (item.suggestion.length > 0) {
        Text('建议：' + item.suggestion)
          .fontSize(12)
          .fontColor(Theme.subText)
          .width('100%')
          .lineHeight(18)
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
      if (this.loading) {
        StateHint({ loading: true, message: '正在加载错题与掌握度…' })
      } else if (this.error.length > 0) {
        Column({ space: 12 }) {
          StateHint({ message: this.error, isError: true })
          Button('重试')
            .height(40)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadAll();
            })
        }
        .width('100%')
        .padding(24)
      } else if (this.goalId === 0) {
        Column({ space: 12 }) {
          Text('还没有考试目标')
            .fontSize(18)
            .fontWeight(FontWeight.Medium)
            .fontColor(Theme.text)
          Text('请先在 Web 端创建考试目标并录入错题，然后回到本页刷新。')
            .fontSize(13)
            .fontColor(Theme.subText)
            .textAlign(TextAlign.Center)
          Button('刷新')
            .height(40)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadAll();
            })
        }
        .width('100%')
        .padding(28)
        .alignItems(HorizontalAlign.Center)
      } else {
        Scroll() {
          Column() {
            Row() {
              Text('错题与掌握度')
                .fontSize(23)
                .fontWeight(FontWeight.Bold)
                .fontColor(Theme.text)
                .layoutWeight(1)
              Text('刷新')
                .fontSize(13)
                .fontColor(Theme.primary)
                .onClick(() => {
                  this.loadAll();
                })
            }
            .width('100%')
            .margin({ bottom: 14 })

            Text('四类错因（全量）')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            Row({ space: 8 }) {
              this.CategoryCard('概念不清', this.summary.by_category.concept)
              this.CategoryCard('方法不当', this.summary.by_category.method)
            }
            .width('100%')
            .margin({ bottom: 8 })

            Row({ space: 8 }) {
              this.CategoryCard('粗心大意', this.summary.by_category.careless)
              this.CategoryCard('时间不足', this.summary.by_category.time)
            }
            .width('100%')
            .margin({ bottom: 14 })

            Text('累计错题 ' + this.summary.total + ' 道 · 近 7 天 ' + this.summary.last_7_days + ' 道 · 薄弱点 ' + this.summary.weak_points + ' 个')
              .fontSize(12)
              .fontColor(Theme.subText)
              .width('100%')
              .margin({ bottom: 16 })

            Text('知识点掌握度')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            if (this.mastery.length === 0) {
              Text('暂无掌握度数据')
                .fontSize(13)
                .fontColor(Theme.subText)
                .width('100%')
                .padding(16)
                .backgroundColor(Theme.card)
                .borderRadius(14)
                .margin({ bottom: 14 })
            } else {
              Column() {
                ForEach(this.mastery, (item: MasteryItem) => {
                  this.MasteryRow(item)
                }, (item: MasteryItem) => '' + item.kp_id)
              }
              .width('100%')
              .padding(14)
              .backgroundColor(Theme.card)
              .borderRadius(14)
              .margin({ bottom: 14 })
            }

            Text('错题记录')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            if (this.mistakes.length === 0) {
              Text('还没有错题记录。测验或手动录入后会出现在这里。')
                .fontSize(13)
                .fontColor(Theme.subText)
                .width('100%')
                .padding(16)
                .backgroundColor(Theme.card)
                .borderRadius(14)
            } else {
              ForEach(this.mistakes, (item: Mistake) => {
                this.MistakeCard(item)
              }, (item: Mistake) => '' + item.id)
            }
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