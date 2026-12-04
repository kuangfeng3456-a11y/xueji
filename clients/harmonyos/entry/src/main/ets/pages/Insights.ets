import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import {
  Achievement,
  HeatmapDay,
  Insight,
  MonteCarlo,
  RadarDimension,
  TwinForecast,
  TwinHorizon,
  emptyInsight,
  emptyMonteCarlo,
  emptyTwinForecast
} from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Component
export struct InsightsPage {
  @StorageProp('currentGoalId') @Watch('onGoalChanged') goalId: number = 0;
  @State insight: Insight = emptyInsight();
  @State twin: TwinForecast = emptyTwinForecast();
  @State monteCarlo: MonteCarlo = emptyMonteCarlo();
  @State days: number = 7;
  @State loading: boolean = true;
  @State error: string = '';
  @State mcLoading: boolean = false;
  @State mcError: string = '';

  aboutToAppear(): void {
    this.loadAll();
  }

  private onGoalChanged(): void {
    this.loadAll();
  }

  private async loadAll(): Promise<void> {
    this.loading = true;
    this.error = '';
    this.mcError = '';
    try {
      await Store.ensureReady();
      const gid: number = Store.getCurrentGoalId();
      if (gid <= 0) {
        this.insight = emptyInsight();
        this.twin = emptyTwinForecast();
        this.monteCarlo = emptyMonteCarlo();
        this.loading = false;
        return;
      }
      const insightData: Insight = await ApiClient.get<Insight>('/goals/' + gid + '/insights');
      const twinData: TwinForecast = await ApiClient.get<TwinForecast>('/goals/' + gid + '/twin/forecast');
      const mcData: MonteCarlo = await ApiClient.get<MonteCarlo>(
        '/goals/' + gid + '/forecast/montecarlo?days=' + this.days
      );
      this.insight = insightData;
      this.twin = twinData;
      this.monteCarlo = mcData;
    } catch (err) {
      this.error = (err as ApiError).message;
    } finally {
      this.loading = false;
    }
  }

  private async loadMonteCarlo(days: number): Promise<void> {
    const gid: number = Store.getCurrentGoalId();
    if (gid <= 0) {
      return;
    }
    this.days = days;
    this.mcLoading = true;
    this.mcError = '';
    try {
      const data: MonteCarlo = await ApiClient.get<MonteCarlo>(
        '/goals/' + gid + '/forecast/montecarlo?days=' + days
      );
      this.monteCarlo = data;
    } catch (err) {
      this.mcError = (err as ApiError).message;
    } finally {
      this.mcLoading = false;
    }
  }

  private recentHeatmap(): HeatmapDay[] {
    if (this.insight.heatmap.length <= 14) {
      return this.insight.heatmap;
    }
    return this.insight.heatmap.slice(this.insight.heatmap.length - 14);
  }

  private percent(value: number): string {
    return Math.round(value * 100) + '%';
  }

  private fatigueColor(): string {
    const level: string = this.insight.fatigue.level;
    if (level === 'high' || level === 'critical') {
      return Theme.danger;
    }
    if (level === 'medium') {
      return Theme.warning;
    }
    return Theme.success;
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
    .margin({ top: 8, bottom: 8 })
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
  private RadarRow(item: RadarDimension) {
    Column({ space: 5 }) {
      Row() {
        Text(item.label)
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
  private HeatRow(day: HeatmapDay) {
    Row({ space: 10 }) {
      Text(Fmt.shortDate(day.day))
        .fontSize(12)
        .fontColor(Theme.subText)
        .width(42)
      Text('')
        .width(10)
        .height(10)
        .borderRadius(5)
        .backgroundColor(Theme.heatColor(day.level))
      Text(day.minutes + ' 分钟 · ' + day.done + ' 个任务')
        .fontSize(12)
        .fontColor(Theme.text)
        .layoutWeight(1)
    }
    .width('100%')
    .padding({ top: 5, bottom: 5 })
  }

  @Builder
  private HorizonRow(item: TwinHorizon) {
    Column({ space: 4 }) {
      Row() {
        Text(item.horizon_days + ' 天后')
          .fontSize(14)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(this.percent(item.projected_mastery))
          .fontSize(14)
          .fontWeight(FontWeight.Medium)
          .fontColor(Theme.primary)
      }
      .width('100%')
      Text('区间 ' + this.percent(item.low) + ' ~ ' + this.percent(item.high) + '，置信度 ' + this.percent(item.confidence))
        .fontSize(12)
        .fontColor(Theme.subText)
        .width('100%')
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
        StateHint({ loading: true, message: '计算学情洞察与预测…' })
      } else if (this.error.length > 0) {
        Column({ space: 12 }) {
          Text('洞察加载失败')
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
              this.loadAll();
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
          Text('请先在 Web 端创建目标，洞察与预测才会有数据。')
            .fontSize(13)
            .fontColor(Theme.subText)
            .textAlign(TextAlign.Center)
          Button('刷新')
            .height(36)
            .fontSize(13)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadAll();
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
                Text('学情洞察')
                  .fontSize(24)
                  .fontWeight(FontWeight.Bold)
                  .fontColor(Theme.text)
                Text('热力 · 能力 · 疲劳 · 双胞胎与蒙特卡洛预测')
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
                  this.loadAll();
                })
            }
            .width('100%')
            .margin({ bottom: 8 })

            if (this.insight.ai_report !== undefined && this.insight.ai_report !== null && this.insight.ai_report.text !== undefined && this.insight.ai_report.text !== null && this.insight.ai_report.text.length > 0) {
              Column({ space: 6 }) {
                Text('AI 学情报告')
                  .fontSize(13)
                  .fontColor(Theme.primary)
                Text(this.insight.ai_report.text)
                  .fontSize(14)
                  .fontColor(Theme.text)
                  .lineHeight(21)
              }
              .width('100%')
              .padding(14)
              .backgroundColor(Theme.primaryLight)
              .borderRadius(14)
              .alignItems(HorizontalAlign.Start)
              .margin({ bottom: 12 })
            }

            Row({ space: 8 }) {
              Column({ space: 3 }) {
                Text(this.insight.streak + ' 天')
                  .fontSize(18)
                  .fontWeight(FontWeight.Bold)
                  .fontColor(Theme.success)
                Text('连续学习')
                  .fontSize(11)
                  .fontColor(Theme.subText)
              }
              .layoutWeight(1)
              .padding(12)
              .backgroundColor(Theme.card)
              .borderRadius(12)
              .border({ width: 1, color: Theme.border })

              Column({ space: 3 }) {
                Text(this.insight.total_minutes + '')
                  .fontSize(18)
                  .fontWeight(FontWeight.Bold)
                  .fontColor(Theme.primary)
                Text('累计分钟')
                  .fontSize(11)
                  .fontColor(Theme.subText)
              }
              .layoutWeight(1)
              .padding(12)
              .backgroundColor(Theme.card)
              .borderRadius(12)
              .border({ width: 1, color: Theme.border })

              Column({ space: 3 }) {
                Text(this.insight.active_days + '')
                  .fontSize(18)
                  .fontWeight(FontWeight.Bold)
                  .fontColor(Theme.warning)
                Text('活跃天数')
                  .fontSize(11)
                  .fontColor(Theme.subText)
              }
              .layoutWeight(1)
              .padding(12)
              .backgroundColor(Theme.card)
              .borderRadius(12)
              .border({ width: 1, color: Theme.border })
            }
            .width('100%')
            .margin({ bottom: 8 })

            this.SectionTitle('能力雷达', '综合得分 ' + this.percent(this.insight.radar_score))
            if (this.insight.radar.length === 0) {
              this.EmptyBox('暂无能力维度数据。')
            } else {
              ForEach(this.insight.radar, (item: RadarDimension) => {
                this.RadarRow(item)
              }, (item: RadarDimension): string => item.key)
            }

            this.SectionTitle('疲劳指数', this.insight.fatigue.advice)
            Row({ space: 12 }) {
              Text(this.insight.fatigue.score + '')
                .fontSize(30)
                .fontWeight(FontWeight.Bold)
                .fontColor(this.fatigueColor())
              Column({ space: 4 }) {
                Text('等级：' + this.insight.fatigue.level)
                  .fontSize(13)
                  .fontColor(Theme.text)
                Text(this.insight.fatigue.factors.length > 0 ?
                  this.insight.fatigue.factors.join('、') : '暂无明显疲劳因素')
                  .fontSize(12)
                  .fontColor(Theme.subText)
              }
              .alignItems(HorizontalAlign.Start)
              .layoutWeight(1)
            }
            .width('100%')
            .padding(14)
            .backgroundColor(Theme.card)
            .borderRadius(12)
            .border({ width: 1, color: Theme.border })

            this.SectionTitle('学习热力', '最近 14 天的投入')
            if (this.recentHeatmap().length === 0) {
              this.EmptyBox('暂无学习热力数据。')
            } else {
              Column() {
                ForEach(this.recentHeatmap(), (day: HeatmapDay) => {
                  this.HeatRow(day)
                }, (day: HeatmapDay): string => day.day)
              }
              .width('100%')
              .padding(12)
              .backgroundColor(Theme.card)
              .borderRadius(12)
              .border({ width: 1, color: Theme.border })
            }

            this.SectionTitle('成就', '解锁 ' + this.unlockedCount() + ' / ' + this.insight.achievements.length)
            if (this.insight.achievements.length === 0) {
              this.EmptyBox('暂无成就数据。')
            } else {
              ForEach(this.insight.achievements, (item: Achievement) => {
                Row({ space: 10 }) {
                  Text(item.unlocked ? '★' : '☆')
                    .fontSize(18)
                    .fontColor(item.unlocked ? Theme.warning : Theme.subText)
                  Column({ space: 3 }) {
                    Text(item.name)
                      .fontSize(14)
                      .fontColor(Theme.text)
                    Text(item.description)
                      .fontSize(12)
                      .fontColor(Theme.subText)
                  }
                  .alignItems(HorizontalAlign.Start)
                  .layoutWeight(1)
                  Text(item.progress + '/' + item.target)
                    .fontSize(12)
                    .fontColor(item.unlocked ? Theme.success : Theme.subText)
                }
                .width('100%')
                .padding(12)
                .backgroundColor(Theme.card)
                .borderRadius(12)
                .border({ width: 1, color: Theme.border })
                .margin({ bottom: 8 })
              }, (item: Achievement): string => item.code)
            }

            this.SectionTitle('双胞胎预测', '未来 7 / 14 / 30 天的掌握度区间')
            if (this.twin.insufficient === true) {
              this.EmptyBox('数据点不足，预测仅供参考：' + (this.twin.uncertainty !== undefined ? this.twin.uncertainty : ''))
            }
            if (this.twin.horizons.length === 0) {
              this.EmptyBox('暂无双胞胎预测数据。')
            } else {
              ForEach(this.twin.horizons, (item: TwinHorizon) => {
                this.HorizonRow(item)
              }, (item: TwinHorizon): string => item.horizon_days.toString())
            }

            this.SectionTitle('蒙特卡洛预测', '考试日得分区间 P10 / P50 / P90')
            Row({ space: 8 }) {
              Button('7 天')
                .height(32)
                .fontSize(12)
                .backgroundColor(this.days === 7 ? Theme.primary : Theme.card)
                .fontColor(this.days === 7 ? '#FFFFFF' : Theme.primary)
                .borderRadius(8)
                .border({ width: 1, color: this.days === 7 ? Theme.primary : Theme.border })
                .onClick(() => {
                  this.loadMonteCarlo(7);
                })
              Button('14 天')
                .height(32)
                .fontSize(12)
                .backgroundColor(this.days === 14 ? Theme.primary : Theme.card)
                .fontColor(this.days === 14 ? '#FFFFFF' : Theme.primary)
                .borderRadius(8)
                .border({ width: 1, color: this.days === 14 ? Theme.primary : Theme.border })
                .onClick(() => {
                  this.loadMonteCarlo(14);
                })
              Button('30 天')
                .height(32)
                .fontSize(12)
                .backgroundColor(this.days === 30 ? Theme.primary : Theme.card)
                .fontColor(this.days === 30 ? '#FFFFFF' : Theme.primary)
                .borderRadius(8)
                .border({ width: 1, color: this.days === 30 ? Theme.primary : Theme.border })
                .onClick(() => {
                  this.loadMonteCarlo(30);
                })
            }
            .width('100%')
            .margin({ bottom: 8 })

            if (this.mcError.length > 0) {
              Text(this.mcError)
                .fontSize(12)
                .fontColor(Theme.danger)
                .width('100%')
                .margin({ bottom: 8 })
            }

            if (this.mcLoading) {
              Row({ space: 8 }) {
                LoadingProgress()
                  .width(18)
                  .height(18)
                  .color(Theme.primary)
                Text('重新计算预测区间…')
                  .fontSize(12)
                  .fontColor(Theme.subText)
              }
              .width('100%')
              .padding(12)
            } else {
              Column({ space: 8 }) {
                Row() {
                  Text('P10')
                    .fontSize(12)
                    .fontColor(Theme.subText)
                    .layoutWeight(1)
                  Text(this.monteCarlo.score_p10 + ' 分')
                    .fontSize(14)
                    .fontColor(Theme.text)
                }
                .width('100%')
                Row() {
                  Text('P50')
                    .fontSize(12)
                    .fontColor(Theme.subText)
                    .layoutWeight(1)
                  Text(this.monteCarlo.score_p50 + ' 分')
                    .fontSize(14)
                    .fontWeight(FontWeight.Medium)
                    .fontColor(Theme.primary)
                }
                .width('100%')
                Row() {
                  Text('P90')
                    .fontSize(12)
                    .fontColor(Theme.subText)
                    .layoutWeight(1)
                  Text(this.monteCarlo.score_p90 + ' 分')
                    .fontSize(14)
                    .fontColor(Theme.text)
                }
                .width('100%')
                Text('达到目标 ' + this.monteCarlo.target_score + ' 分的概率：' + this.percent(this.monteCarlo.probability_to_target))
                  .fontSize(12)
                  .fontColor(Theme.subText)
                  .width('100%')
                Text('剩余 ' + this.monteCarlo.days_left + ' 天 · 样本 ' + this.monteCarlo.samples + ' 次 · ' + (this.monteCarlo.method !== undefined ? this.monteCarlo.method : ''))
                  .fontSize(11)
                  .fontColor(Theme.subText)
                  .width('100%')
                if (this.monteCarlo.note !== undefined && this.monteCarlo.note.length > 0) {
                  Text(this.monteCarlo.note)
                    .fontSize(11)
                    .fontColor(Theme.subText)
                    .width('100%')
                }
              }
              .width('100%')
              .padding(14)
              .backgroundColor(Theme.card)
              .borderRadius(12)
              .border({ width: 1, color: Theme.border })
              .alignItems(HorizontalAlign.Start)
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

  private unlockedCount(): number {
    let count: number = 0;
    for (let i = 0; i < this.insight.achievements.length; i++) {
      if (this.insight.achievements[i].unlocked) {
        count = count + 1;
      }
    }
    return count;
  }
}