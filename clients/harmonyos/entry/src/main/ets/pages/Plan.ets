import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import { Task, TaskDayGroup, TaskStatusRequest } from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Component
export struct PlanPage {
  @StorageProp('currentGoalId') @Watch('onGoalChanged') goalId: number = 0;
  @State tasks: Task[] = [];
  @State groups: TaskDayGroup[] = [];
  @State loading: boolean = true;
  @State error: string = '';
  @State actionError: string = '';
  @State busyTaskId: number = 0;

  aboutToAppear(): void {
    this.loadTasks();
  }

  private onGoalChanged(): void {
    this.loadTasks();
  }

  private async loadTasks(): Promise<void> {
    this.loading = true;
    this.error = '';
    this.actionError = '';
    try {
      await Store.ensureReady();
      const gid: number = Store.getCurrentGoalId();
      if (gid <= 0) {
        this.tasks = [];
        this.groups = [];
        this.loading = false;
        return;
      }
      const list: Task[] = await ApiClient.get<Task[]>('/goals/' + gid + '/tasks');
      const sorted: Task[] = list.slice();
      sorted.sort((a: Task, b: Task): number => {
        if (a.day < b.day) {
          return -1;
        }
        if (a.day > b.day) {
          return 1;
        }
        return a.id - b.id;
      });
      this.tasks = sorted;
      this.groups = this.buildGroups(sorted);
    } catch (err) {
      this.error = (err as ApiError).message;
    } finally {
      this.loading = false;
    }
  }

  private buildGroups(tasks: Task[]): TaskDayGroup[] {
    const groups: TaskDayGroup[] = [];
    for (let i = 0; i < tasks.length; i++) {
      const task: Task = tasks[i];
      let index: number = groups.length - 1;
      if (index < 0 || groups[index].day !== task.day) {
        const group: TaskDayGroup = {
          day: task.day,
          tasks: [],
          done: 0,
          total: 0
        };
        groups.push(group);
        index = groups.length - 1;
      }
      groups[index].tasks.push(task);
      groups[index].total = groups[index].total + 1;
      if (task.status === 'done') {
        groups[index].done = groups[index].done + 1;
      }
    }
    return groups;
  }

  private async updateStatus(task: Task, status: string): Promise<void> {
    const gid: number = Store.getCurrentGoalId();
    if (gid <= 0 || this.busyTaskId > 0) {
      return;
    }
    this.busyTaskId = task.id;
    this.actionError = '';
    try {
      const body: TaskStatusRequest = { status: status };
      await ApiClient.post<Task>(
        '/goals/' + gid + '/tasks/' + task.id + '/status',
        body
      );
      const next: Task[] = this.tasks.slice();
      for (let i = 0; i < next.length; i++) {
        if (next[i].id === task.id) {
          next[i].status = status;
        }
      }
      this.tasks = next;
      this.groups = this.buildGroups(next);
    } catch (err) {
      this.actionError = (err as ApiError).message;
    } finally {
      this.busyTaskId = 0;
    }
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
  private TaskRow(task: Task) {
    Column({ space: 8 }) {
      Row() {
        Column({ space: 4 }) {
          Text(task.title)
            .fontSize(15)
            .fontColor(Theme.text)
            .maxLines(2)
            .textOverflow({ overflow: TextOverflow.Ellipsis })
          Text(task.type + ' · ' + task.duration_min + ' 分钟' + (task.kp_name !== undefined ? ' · ' + task.kp_name : ''))
            .fontSize(12)
            .fontColor(Theme.subText)
        }
        .alignItems(HorizontalAlign.Start)
        .layoutWeight(1)

        Text(this.statusLabel(task.status))
          .fontSize(11)
          .fontColor(Theme.statusColor(task.status))
          .padding({ left: 8, right: 8, top: 3, bottom: 3 })
          .backgroundColor(Theme.bg)
          .borderRadius(8)
      }
      .width('100%')
      .alignItems(VerticalAlign.Top)

      if (task.status === 'pending') {
        Row({ space: 8 }) {
          Button(this.busyTaskId === task.id ? '提交中…' : '完成')
            .height(32)
            .fontSize(13)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .borderRadius(8)
            .enabled(this.busyTaskId === 0)
            .onClick(() => {
              this.updateStatus(task, 'done');
            })
          Button('跳过')
            .height(32)
            .fontSize(13)
            .backgroundColor(Theme.card)
            .fontColor(Theme.subText)
            .borderRadius(8)
            .border({ width: 1, color: Theme.border })
            .enabled(this.busyTaskId === 0)
            .onClick(() => {
              this.updateStatus(task, 'skipped');
            })
        }
        .width('100%')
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
        StateHint({ loading: true, message: '加载学习计划…' })
      } else if (this.error.length > 0) {
        Column({ space: 12 }) {
          Text('计划加载失败')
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
              this.loadTasks();
            })
        }
        .width('100%')
        .layoutWeight(1)
        .padding(32)
        .justifyContent(FlexAlign.Center)
      } else {
        Column() {
          Row() {
            Column({ space: 4 }) {
              Text('学习计划')
                .fontSize(24)
                .fontWeight(FontWeight.Bold)
                .fontColor(Theme.text)
              Text('按天查看任务，完成或跳过后会同步到后端')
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
                this.loadTasks();
              })
          }
          .width('100%')
          .padding({ left: 16, right: 16, top: 16, bottom: 10 })

          if (this.actionError.length > 0) {
            Text(this.actionError)
              .fontSize(12)
              .fontColor(Theme.danger)
              .width('100%')
              .padding({ left: 16, right: 16, bottom: 8 })
          }

          if (this.goalId <= 0) {
            Text('还没有学习目标，请先在 Web 端创建目标并生成计划。')
              .fontSize(13)
              .fontColor(Theme.subText)
              .textAlign(TextAlign.Center)
              .padding(24)
              .width('100%')
          } else if (this.groups.length === 0) {
            Text('计划还是空的，请先在学迹 Web 端生成学习计划。')
              .fontSize(13)
              .fontColor(Theme.subText)
              .textAlign(TextAlign.Center)
              .padding(24)
              .width('100%')
          } else {
            Scroll() {
              Column() {
                ForEach(this.groups, (group: TaskDayGroup) => {
                  Row() {
                    Text(group.day)
                      .fontSize(15)
                      .fontWeight(FontWeight.Medium)
                      .fontColor(Theme.text)
                      .layoutWeight(1)
                    Text(group.done + '/' + group.total + ' 完成')
                      .fontSize(12)
                      .fontColor(group.done === group.total ? Theme.success : Theme.subText)
                  }
                  .width('100%')
                  .padding({ top: 8, bottom: 8 })

                  ForEach(group.tasks, (task: Task) => {
                    this.TaskRow(task)
                  }, (task: Task): string => task.id.toString())
                }, (group: TaskDayGroup): string => group.day)
              }
              .width('100%')
              .padding({ left: 16, right: 16, bottom: 16 })
            }
            .width('100%')
            .layoutWeight(1)
            .scrollBar(BarState.Off)
          }
        }
        .width('100%')
        .layoutWeight(1)
      }
    }
    .width('100%')
    .height('100%')
    .backgroundColor(Theme.bg)
  }
}