import { router } from '@kit.ArkUI';
import { Store } from '../common/Store';
import { ApiClient } from '../common/ApiClient';
import { Theme, StateHint } from '../common/Theme';
import { DashboardPage } from './Dashboard';
import { PlanPage } from './Plan';
import { PracticePage } from './Practice';
import { InsightsPage } from './Insights';

@Entry
@Component
struct Index {
  @State currentTab: number = 0;
  @State ready: boolean = false;

  aboutToAppear(): void {
    this.bootstrap();
  }

  private async bootstrap(): Promise<void> {
    await Store.ensureReady();
    if (Store.getToken().length === 0) {
      router.replaceUrl({ url: 'pages/LoginPage' }).catch(() => {
        console.error('redirect to login failed');
      });
      return;
    }
    this.ready = true;
  }

  build() {
    Column() {
      if (!this.ready) {
        StateHint({ loading: true, message: '正在进入学迹…' })
      } else {
        Tabs({ barPosition: BarPosition.End, index: this.currentTab }) {
          TabContent() {
            DashboardPage()
          }
          .tabBar('今日')

          TabContent() {
            PlanPage()
          }
          .tabBar('计划')

          TabContent() {
            PracticePage()
          }
          .tabBar('练习')

          TabContent() {
            InsightsPage()
          }
          .tabBar('洞察')

          TabContent() {
            ProfilePage()
          }
          .tabBar('我的')
        }
        .barHeight(56)
        .barMode(BarMode.Fixed)
        .width('100%')
        .layoutWeight(1)
        .onChange((index: number) => {
          this.currentTab = index;
        })
      }
    }
    .width('100%')
    .height('100%')
    .backgroundColor(Theme.bg)
  }
}

@Component
struct ProfilePage {
  @StorageProp('nickname') nickname: string = '同学';
  @State base: string = '';

  aboutToAppear(): void {
    this.base = ApiClient.getBase();
  }

  private async logout(): Promise<void> {
    await Store.clearAll();
    router.replaceUrl({ url: 'pages/LoginPage' }).catch(() => {
      console.error('logout redirect failed');
    });
  }

  @Builder
  private EntryRow(title: string, desc: string, url: string) {
    Row({ space: 12 }) {
      Column({ space: 4 }) {
        Text(title)
          .fontSize(15)
          .fontColor(Theme.text)
        Text(desc)
          .fontSize(12)
          .fontColor(Theme.subText)
      }
      .alignItems(HorizontalAlign.Start)
      .layoutWeight(1)

      Text('›')
        .fontSize(18)
        .fontColor(Theme.subText)
    }
    .width('100%')
    .padding(14)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .border({ width: 1, color: Theme.border })
    .margin({ bottom: 8 })
    .onClick(() => {
      router.pushUrl({ url: url }).catch(() => {
        console.error('open page failed: ' + url);
      });
    })
  }

  build() {
    Scroll() {
      Column() {
        Row({ space: 12 }) {
          Text(this.nickname.length > 0 ? this.nickname.substring(0, 1) : '学')
            .fontSize(22)
            .fontColor('#FFFFFF')
            .width(48)
            .height(48)
            .textAlign(TextAlign.Center)
            .backgroundColor(Theme.primary)
            .borderRadius(24)
          Column({ space: 4 }) {
            Text(this.nickname)
              .fontSize(20)
              .fontWeight(FontWeight.Bold)
              .fontColor(Theme.text)
            Text('学迹 · AI 学习教练')
              .fontSize(12)
              .fontColor(Theme.subText)
          }
          .alignItems(HorizontalAlign.Start)
          .layoutWeight(1)
        }
        .width('100%')
        .padding(16)
        .backgroundColor(Theme.card)
        .borderRadius(16)
        .border({ width: 1, color: Theme.border })
        .margin({ bottom: 14 })

        Text('更多功能')
          .fontSize(17)
          .fontWeight(FontWeight.Medium)
          .fontColor(Theme.text)
          .width('100%')
          .margin({ bottom: 8 })

        this.EntryRow('错题本', '四类错因、知识点掌握度', 'pages/Mistakes')
        this.EntryRow('完整随堂测', '独立成页的随堂测与解析', 'pages/Quiz')
        this.EntryRow('闪卡复习', '翻卡、记住与忘记', 'pages/Flashcards')
        this.EntryRow('知识地图', '知识点关系、漏洞与风险预警', 'pages/KnowledgeMap')
        this.EntryRow('评测中心', '历史评测、运行评测、合成学员', 'pages/EvalCenter')
        this.EntryRow('系统接入', '接入项状态与应用运行信息', 'pages/Integrations')
        this.EntryRow('设置', '服务地址与账号', 'pages/SettingsPage')

        Column({ space: 6 }) {
          Text('当前服务地址')
            .fontSize(12)
            .fontColor(Theme.subText)
            .width('100%')
          Text(this.base)
            .fontSize(13)
            .fontColor(Theme.text)
            .width('100%')
        }
        .width('100%')
        .padding(14)
        .backgroundColor(Theme.card)
        .borderRadius(12)
        .border({ width: 1, color: Theme.border })
        .margin({ bottom: 12 })

        Button('退出登录')
          .width('100%')
          .height(46)
          .fontSize(15)
          .backgroundColor(Theme.card)
          .fontColor(Theme.danger)
          .borderRadius(12)
          .border({ width: 1, color: Theme.border })
          .onClick(() => {
            this.logout();
          })
      }
      .width('100%')
      .padding({ left: 16, right: 16, top: 16, bottom: 24 })
      .alignItems(HorizontalAlign.Start)
    }
    .width('100%')
    .height('100%')
    .scrollBar(BarState.Off)
    .backgroundColor(Theme.bg)
  }
}
