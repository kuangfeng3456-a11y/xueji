import { router } from '@kit.ArkUI';
import { http } from '@kit.NetworkKit';
import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import { DashboardData, Task, emptyDashboard } from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Component
export struct DashboardPage {
  @State data: DashboardData = emptyDashboard();
  @State loading: boolean = true;
  @State error: string = '';

  aboutToAppear(): void {
    this.load();
  }

  private async load(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      await Store.ensureReady();
      const goalId: number = Store.getCurrentGoalId();
      let path: string = '/dashboard';
      if (goalId > 0) {
        path = path + '?goal_id=' + goalId;
      }
      const response: DashboardData = await ApiClient.get<DashboardData>(path);
      this.data = response;
      if (response.user.nickname.length > 0) {
        AppStorage.SetOrCreate('nickname', response.user.nickname);
      }
      if (response.goal !== undefined && response.goal.id > 0 && response.goal.id !== goalId) {
        await Store.setCurrentGoalId(response.goal.id);
      }
    } catch (err) {
      this.error = (err as ApiError).message;
    } finally {
      this.loading = false;
    }
  }

  private async finishTask(task: Task): Promise<void> {
    try {
      await ApiClient.send(
        http.RequestMethod.PUT,
        '/goals/tasks/' + task.id.toString(),
        '{"status":"done"}'
      );
      await this.load();
    } catch (err) {
      this.error = (err as ApiError).message;
    }
  }

  private open(url: string): void {
    router.pushUrl({ url: url }).catch(() => {
      console.error('open page failed: ' + url);
    });
  }

  private hasGoal(): boolean {
    return this.data.goal !== undefined;
  }

  private examName(): string {
    if (this.data.goal === undefined) {
      return '';
    }
    return this.data.goal.exam_name;
  }

  private examDate(): string {
    if (this.data.goal === undefined) {
      return '';
    }
    return this.data.goal.exam_date;
  }

  private daysLeft(): number {
    if (this.data.goal === undefined) {
      return 0;
    }
    const value: number | undefined = this.data.goal.days_left;
    if (value === undefined) {
      return 0;
    }
    return value;
  }

  private doneCount(): number {
    let count: number = 0;
    for (let i = 0; i < this.data.today_tasks.length; i++) {
      if (this.data.today_tasks[i].status === 'done') {
        count = count + 1;
      }
    }
    return count;
  }

  private todayTaskCount(): number {
    return this.data.today_tasks.length;
  }

  private statusLabel(status: string): string {
    if (status === 'done') {
      return '已完成';
    }
    if (status === 'skipped') {
      return '已跳过';
    }
    return '待完成';
  }

  @Builder
  private StatCard(label: string, value: string, color: string) {
    Column({ space: 4 }) {
      Text(value)
        .fontSize(20)
        .fontWeight(FontWeight.Bold)
        .fontColor(color)
      Text(label)
        .fontSize(12)
        .fontColor(Theme.subText)
    }
    .layoutWeight(1)
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .border({ width: 1, color: Theme.border })
  }

  @Builder
  private TaskRow(task: Task) {
    Column({ space: 6 }) {
      Row() {
        Text(task.title)
          .fontSize(15)
          .fontColor(Theme.text)
          .layoutWeight(1)
          .maxLines(2)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
        Text(this.statusLabel(task.status))
          .fontSize(11)
          .fontColor(Theme.statusColor(task.status))
          .backgroundColor(Theme.bg)
          .padding({ left: 8, right: 8, top: 3, bottom: 3 })
          .borderRadius(8)
      }
      .width('100%')
      .alignItems(VerticalAlign.Center)

      Text(task.type + ' · ' + task.duration_min + ' 分钟' + (task.kp_name !== undefined ? ' · ' + task.kp_name : ''))
        .fontSize(12)
        .fontColor(Theme.subText)
        .width('100%')

      if (task.status === 'pending') {
        Button('完成')
          .height(32)
          .fontSize(12)
          .backgroundColor(Theme.primary)
          .fontColor('#FFFFFF')
          .margin({ top: 4 })
          .onClick(() => {
            this.finishTask(task);
          })
      }
    }
    .width('100%')
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .border({ width: 1, color: Theme.border })
    .margin({ bottom: 8 })
  }

  @Builder
  private EmptyHint(text: string) {
    Text(text)
      .fontSize(13)
      .fontColor(Theme.subText)
      .width('100%')
      .padding(16)
      .backgroundColor(Theme.card)
      .borderRadius(12)
      .border({ width: 1, color: Theme.border })
      .textAlign(TextAlign.Center)
  }

  @Builder
  private QuickActions() {
    Row({ space: 8 }) {
      this.actionButton('拍题', 'pages/CapturePage')
      this.actionButton('口语', 'pages/CoachPage')
      this.actionButton('复盘', 'pages/ReviewPage')
    }
    .width('100%')
    .margin({ bottom: 14 })
  }

  @Builder
  private actionButton(label: string, url: string) {
    Button(label)
      .layoutWeight(1)
      .height(38)
      .fontSize(14)
      .backgroundColor(Theme.primaryLight)
      .fontColor(Theme.primary)
      .onClick(() => {
        this.open(url);
      })
  }

  build() {
    Column() {
      if (this.loading) {
        StateHint({ loading: true, message: '加载今日数据…' })
      } else if (this.error.length > 0) {
        Column({ space: 12 }) {
          Text('加载失败')
            .fontSize(16)
            .fontWeight(FontWeight.Medium)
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
              this.load();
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
                Text('你好，' + this.data.user.nickname)
                  .fontSize(24)
                  .fontWeight(FontWeight.Bold)
                  .fontColor(Theme.text)
                Text('今天也要稳步前进 · ' + this.data.server_date)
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
                  this.load();
                })
            }
            .width('100%')
            .margin({ bottom: 14 })

            if (this.hasGoal()) {
              Column({ space: 8 }) {
                Row() {
                  Text(this.examName())
                    .fontSize(18)
                    .fontWeight(FontWeight.Medium)
                    .fontColor('#FFFFFF')
                    .layoutWeight(1)
                  Text('剩余 ' + this.daysLeft() + ' 天')
                    .fontSize(13)
                    .fontColor('#FFFFFF')
                }
                .width('100%')
                Text('考试日期：' + this.examDate())
                  .fontSize(12)
                  .fontColor('#E8F0FF')
                  .width('100%')
              }
              .padding(16)
              .width('100%')
              .backgroundColor(Theme.primary)
              .borderRadius(16)
              .margin({ bottom: 12 })
            } else {
              Column({ space: 8 }) {
                Text('还没有学习目标')
                  .fontSize(16)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(Theme.text)
                Text('请先在学迹 Web 端创建目标与计划，然后点击右上角「刷新」。')
                  .fontSize(13)
                  .fontColor(Theme.subText)
              }
              .width('100%')
              .padding(16)
              .backgroundColor(Theme.card)
              .borderRadius(16)
              .border({ width: 1, color: Theme.border })
              .alignItems(HorizontalAlign.Start)
              .margin({ bottom: 12 })
            }

            this.QuickActions()

            Row({ space: 8 }) {
              this.StatCard('连续打卡', this.data.streak + ' 天', Theme.success)
              this.StatCard('今日任务', this.doneCount() + '/' + this.todayTaskCount(), Theme.primary)
              this.StatCard('近 7 天错题', this.data.mistake_count_7d + ' 道', Theme.warning)
            }
            .width('100%')
            .margin({ bottom: 12 })

            if (this.data.coach_message.length > 0) {
              Column({ space: 6 }) {
                Text('教练提醒')
                  .fontSize(13)
                  .fontColor(Theme.primary)
                  .width('100%')
                Text(this.data.coach_message)
                  .fontSize(14)
                  .fontColor(Theme.text)
                  .lineHeight(21)
                  .width('100%')
              }
              .padding(14)
              .width('100%')
              .backgroundColor(Theme.primaryLight)
              .borderRadius(14)
              .margin({ bottom: 14 })
            }

            Text('今日任务')
              .fontSize(17)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 8 })

            if (this.data.today_tasks.length === 0) {
              this.EmptyHint('今天没有安排任务，去「计划」看看后续安排。')
            } else {
              ForEach(this.data.today_tasks, (task: Task) => {
                this.TaskRow(task)
              }, (task: Task): string => task.id.toString())
            }
          }
          .width('100%')
          .padding(16)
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