import { router } from '@kit.ArkUI';
import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import {
  Goal,
  KnowledgeGraph,
  KnowledgeGraphEdge,
  KnowledgeGraphNode,
  GapItem,
  RiskFactor,
  RiskForecast,
  RiskItem,
  emptyKnowledgeGraph,
  emptyRiskForecast
} from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Entry
@Component
struct KnowledgeMapPage {
  onBack: () => void = () => {
    router.back();
  };

  @State goalId: number = 0;
  @State graph: KnowledgeGraph = emptyKnowledgeGraph();
  @State risk: RiskForecast = emptyRiskForecast();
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
        this.graph = emptyKnowledgeGraph();
        this.risk = emptyRiskForecast();
        return;
      }
      const graph: KnowledgeGraph = await ApiClient.get<KnowledgeGraph>(
        '/goals/' + goalId + '/knowledge-graph'
      );
      const risk: RiskForecast = await ApiClient.get<RiskForecast>(
        '/goals/' + goalId + '/risk-forecast'
      );
      this.graph = graph;
      this.risk = risk;
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '加载失败';
    } finally {
      this.loading = false;
    }
  }

  @Builder
  StatBox(label: string, value: string) {
    Column({ space: 3 }) {
      Text(value)
        .fontSize(20)
        .fontWeight(FontWeight.Bold)
        .fontColor(Theme.primary)
      Text(label)
        .fontSize(11)
        .fontColor(Theme.subText)
    }
    .layoutWeight(1)
    .padding(10)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .alignItems(HorizontalAlign.Center)
  }

  @Builder
  RiskCard(item: RiskItem) {
    Column({ space: 8 }) {
      Row() {
        Text(item.kp_name !== undefined && item.kp_name !== null && item.kp_name.length > 0 ? item.kp_name : '知识点 #' + item.kp_id)
          .fontSize(15)
          .fontWeight(FontWeight.Medium)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(item.level)
          .fontSize(11)
          .fontColor(Theme.riskColor(item.level))
          .padding({ left: 8, right: 8, top: 2, bottom: 2 })
          .backgroundColor(Theme.bg)
          .borderRadius(6)
      }
      .width('100%')

      Row() {
        Text('风险分 ' + Fmt.fixed(item.risk_score, 1))
          .fontSize(12)
          .fontColor(Theme.danger)
        Blank()
        Text('置信度 ' + Fmt.pct(item.confidence))
          .fontSize(12)
          .fontColor(Theme.subText)
      }
      .width('100%')

      Progress({ value: item.risk_score, total: 100, type: ProgressType.Linear })
        .color(Theme.riskColor(item.level))
        .backgroundColor(Theme.border)
        .height(6)

      if (item.factors.length > 0) {
        Column({ space: 3 }) {
          ForEach(item.factors, (factor: RiskFactor) => {
            Row() {
              Text(factor.label)
                .fontSize(11)
                .fontColor(Theme.subText)
                .layoutWeight(1)
              Text(Fmt.fixed(factor.contribution, 1))
                .fontSize(11)
                .fontColor(Theme.subText)
            }
            .width('100%')
          }, (factor: RiskFactor) => factor.key)
        }
        .width('100%')
      }
    }
    .width('100%')
    .padding(14)
    .backgroundColor(Theme.card)
    .borderRadius(14)
    .margin({ bottom: 10 })
  }

  @Builder
  NodeRow(item: KnowledgeGraphNode) {
    Column({ space: 6 }) {
      Row() {
        Text(item.name)
          .fontSize(14)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(item.status)
          .fontSize(11)
          .fontColor(Theme.statusColor(item.status))
        Text('错题 ' + item.mistake_count)
          .fontSize(11)
          .fontColor(Theme.subText)
          .margin({ left: 8 })
      }
      .width('100%')

      Progress({ value: item.mastery * 100, total: 100, type: ProgressType.Linear })
        .color(Theme.primary)
        .backgroundColor(Theme.border)
        .height(6)

      Row() {
        Text('权重 ' + Fmt.fixed(item.weight, 1))
          .fontSize(11)
          .fontColor(Theme.subText)
        Blank()
        Text('掌握 ' + Fmt.pct(item.mastery))
          .fontSize(11)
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
  GapRow(item: GapItem) {
    Column({ space: 4 }) {
      Row() {
        Text(item.kp_name)
          .fontSize(13)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(item.status)
          .fontSize(11)
          .fontColor(Theme.statusColor(item.status))
      }
      .width('100%')
      Text(item.evidence)
        .fontSize(11)
        .fontColor(Theme.subText)
        .width('100%')
        .lineHeight(17)
    }
    .width('100%')
    .padding(10)
    .backgroundColor(Theme.card)
    .borderRadius(10)
    .margin({ bottom: 8 })
  }

  @Builder
  EmptyView(message: string) {
    Text(message)
      .fontSize(13)
      .fontColor(Theme.subText)
      .width('100%')
      .padding(16)
      .backgroundColor(Theme.card)
      .borderRadius(14)
      .margin({ bottom: 14 })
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
        StateHint({ loading: true, message: '正在加载知识地图与风险预测…' })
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
          Text('请先在 Web 端创建考试目标并导入知识点。')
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
              Text('知识地图')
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

            Row({ space: 8 }) {
              this.StatBox('节点', '' + this.graph.nodes.length)
              this.StatBox('关系', '' + this.graph.edges.length)
              this.StatBox('候选漏洞', '' + this.graph.candidates.length)
              this.StatBox('已验证', '' + this.graph.verified.length)
            }
            .width('100%')
            .margin({ bottom: 14 })

            Text('风险预警')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            Text('活跃风险 ' + this.risk.active_count + ' 个 · 高风险 ' + this.risk.high_count + ' 个 · 中风险 ' + this.risk.medium_count + ' 个')
              .fontSize(12)
              .fontColor(Theme.subText)
              .width('100%')
              .margin({ bottom: 10 })

            if (this.risk.items.length === 0) {
              this.EmptyView('当前没有触发的风险预警。继续保持复习节奏。')
            } else {
              ForEach(this.risk.items, (item: RiskItem) => {
                this.RiskCard(item)
              }, (item: RiskItem) => '' + item.id)
            }

            Text('知识节点')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ top: 4, bottom: 10 })

            if (this.graph.nodes.length === 0) {
              this.EmptyView('还没有知识点，请先在 Web 端导入资料。')
            } else {
              ForEach(this.graph.nodes, (item: KnowledgeGraphNode) => {
                this.NodeRow(item)
              }, (item: KnowledgeGraphNode) => '' + item.kp_id)
            }

            Text('知识关系（前 12 条）')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ top: 4, bottom: 10 })

            if (this.graph.edges.length === 0) {
              this.EmptyView('暂无显式知识关系。')
            } else {
              Column({ space: 4 }) {
                ForEach(this.graph.edges.slice(0, 12), (edge: KnowledgeGraphEdge, index: number) => {
                  Text('#' + edge.source + '  →  #' + edge.target + '  (' + edge.kind + ')')
                    .fontSize(12)
                    .fontColor(Theme.subText)
                    .width('100%')
                }, (edge: KnowledgeGraphEdge, index: number) => '' + edge.source + '-' + edge.target + '-' + index)
              }
              .width('100%')
              .padding(12)
              .backgroundColor(Theme.card)
              .borderRadius(12)
              .margin({ bottom: 14 })
            }

            Text('漏洞候选')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            if (this.graph.candidates.length === 0) {
              this.EmptyView('暂无候选漏洞。')
            } else {
              ForEach(this.graph.candidates, (item: GapItem) => {
                this.GapRow(item)
              }, (item: GapItem) => '' + item.id)
            }

            Text('已验证漏洞')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ top: 4, bottom: 10 })

            if (this.graph.verified.length === 0) {
              this.EmptyView('暂无已验证漏洞。')
            } else {
              ForEach(this.graph.verified, (item: GapItem) => {
                this.GapRow(item)
              }, (item: GapItem) => '' + item.id)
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