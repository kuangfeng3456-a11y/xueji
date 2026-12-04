import { router } from '@kit.ArkUI';
import { ApiClient, ApiError } from '../common/ApiClient';
import { Store } from '../common/Store';
import {
  Goal,
  Flashcard,
  FlashcardDeck,
  FlashcardReviewRequest,
  FlashcardReviewResult,
  emptyFlashcardDeck
} from '../common/Models';
import { Theme, StateHint, Fmt } from '../common/Theme';

@Entry
@Component
struct FlashcardsPage {
  onBack: () => void = () => {
    router.back();
  };

  @State goalId: number = 0;
  @State deck: FlashcardDeck = emptyFlashcardDeck();
  @State index: number = 0;
  @State flipped: boolean = false;
  @State loading: boolean = true;
  @State reviewing: boolean = false;
  @State finished: boolean = false;
  @State error: string = '';
  @State lastMessage: string = '';

  aboutToAppear(): void {
    this.loadDeck();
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

  async loadDeck(): Promise<void> {
    this.loading = true;
    this.error = '';
    this.finished = false;
    this.index = 0;
    this.flipped = false;
    this.lastMessage = '';
    try {
      const goalId: number = await this.resolveGoalId();
      this.goalId = goalId;
      if (goalId === 0) {
        this.deck = emptyFlashcardDeck();
        return;
      }
      const deck: FlashcardDeck = await ApiClient.get<FlashcardDeck>(
        '/goals/' + goalId + '/flashcards?limit=20'
      );
      this.deck = deck;
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '加载失败';
    } finally {
      this.loading = false;
    }
  }

  currentCard(): Flashcard {
    if (this.index >= 0 && this.index < this.deck.cards.length) {
      return this.deck.cards[this.index];
    }
    return this.deck.cards.length > 0 ? this.deck.cards[0] : emptyCard();
  }

  async review(remembered: boolean): Promise<void> {
    if (this.reviewing || this.index >= this.deck.cards.length) {
      return;
    }
    const card: Flashcard = this.deck.cards[this.index];
    this.reviewing = true;
    this.error = '';
    try {
      const request: FlashcardReviewRequest = { remembered: remembered };
      const response: FlashcardReviewResult = await ApiClient.post<FlashcardReviewResult>(
        '/goals/' + this.goalId + '/flashcards/' + card.kp_id + '/review',
        request
      );
      this.lastMessage = '已记录：掌握度 ' + Fmt.pct(response.mastery) +
        '，剩余待复习 ' + response.remaining_due + ' 张';
      if (this.index + 1 < this.deck.cards.length) {
        this.index = this.index + 1;
        this.flipped = false;
      } else {
        this.finished = true;
      }
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '复习记录失败';
    } finally {
      this.reviewing = false;
    }
  }

  @Builder
  CardFront(card: Flashcard) {
    Column({ space: 14 }) {
      Row() {
        Text(card.due ? '待复习' : '巩固')
          .fontSize(11)
          .fontColor(card.due ? Theme.warning : Theme.primary)
          .padding({ left: 8, right: 8, top: 2, bottom: 2 })
          .backgroundColor(card.due ? '#FFF4E5' : Theme.primaryLight)
          .borderRadius(6)
        Blank()
        Text('掌握 ' + Fmt.pct(card.mastery))
          .fontSize(11)
          .fontColor(Theme.subText)
      }
      .width('100%')

      Text(card.kp_name)
        .fontSize(24)
        .fontWeight(FontWeight.Bold)
        .fontColor(Theme.text)
        .textAlign(TextAlign.Center)
        .width('100%')

      if (card.parent !== undefined && card.parent !== null && card.parent.length > 0) {
        Text('所属：' + card.parent)
          .fontSize(12)
          .fontColor(Theme.subText)
      }

      Text('点击卡片查看背面')
        .fontSize(12)
        .fontColor(Theme.subText)
        .margin({ top: 10 })
    }
    .width('100%')
    .height(300)
    .padding(24)
    .backgroundColor(Theme.card)
    .borderRadius(20)
    .justifyContent(FlexAlign.Center)
    .alignItems(HorizontalAlign.Center)
    .onClick(() => {
      this.flipped = true;
    })
  }

  @Builder
  CardBack(card: Flashcard) {
    Column({ space: 10 }) {
      Row() {
        Text('背面')
          .fontSize(11)
          .fontColor(Theme.primary)
        Blank()
        Text('留存 ' + Fmt.pct(card.retention_now))
          .fontSize(11)
          .fontColor(Theme.subText)
      }
      .width('100%')

      Text(card.kp_name)
        .fontSize(18)
        .fontWeight(FontWeight.Medium)
        .fontColor(Theme.text)
        .width('100%')

      Divider().color(Theme.border)

      Row() {
        Text('稳定度')
          .fontSize(12)
          .fontColor(Theme.subText)
        Blank()
        Text(Fmt.fixed(card.stability_days, 1) + ' 天')
          .fontSize(12)
          .fontColor(Theme.text)
      }
      .width('100%')
      Row() {
        Text('距离目标')
          .fontSize(12)
          .fontColor(Theme.subText)
        Blank()
        Text(card.days_to_target + ' 天')
          .fontSize(12)
          .fontColor(Theme.text)
      }
      .width('100%')
      if (card.next_review_at !== undefined) {
        Row() {
          Text('下次复习')
            .fontSize(12)
            .fontColor(Theme.subText)
          Blank()
          Text(card.next_review_at)
            .fontSize(12)
            .fontColor(Theme.text)
        }
        .width('100%')
      }

      if (card.reason.length > 0) {
        Text(card.reason)
          .fontSize(12)
          .fontColor(Theme.subText)
          .width('100%')
          .lineHeight(18)
          .padding(10)
          .backgroundColor(Theme.bg)
          .borderRadius(8)
      }

      Text('点击返回正面')
        .fontSize(11)
        .fontColor(Theme.subText)
        .margin({ top: 4 })
    }
    .width('100%')
    .height(300)
    .padding(22)
    .backgroundColor(Theme.card)
    .borderRadius(20)
    .alignItems(HorizontalAlign.Start)
    .onClick(() => {
      this.flipped = false;
    })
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
        StateHint({ loading: true, message: '正在加载闪卡…' })
      } else if (this.error.length > 0 && this.deck.cards.length === 0) {
        Column({ space: 12 }) {
          StateHint({ message: this.error, isError: true })
          Button('重试')
            .height(40)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadDeck();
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
              this.loadDeck();
            })
        }
        .width('100%')
        .padding(28)
        .alignItems(HorizontalAlign.Center)
      } else if (this.deck.cards.length === 0) {
        Column({ space: 12 }) {
          Text('暂无闪卡')
            .fontSize(18)
            .fontWeight(FontWeight.Medium)
            .fontColor(Theme.text)
          Text('导入知识点后，系统会按遗忘曲线生成复习卡片。')
            .fontSize(13)
            .fontColor(Theme.subText)
            .textAlign(TextAlign.Center)
          Button('刷新')
            .height(40)
            .backgroundColor(Theme.primary)
            .fontColor('#FFFFFF')
            .onClick(() => {
              this.loadDeck();
            })
        }
        .width('100%')
        .height('100%')
        .padding(28)
        .justifyContent(FlexAlign.Center)
        .alignItems(HorizontalAlign.Center)
      } else {
        Scroll() {
          Column() {
            Row() {
              Text('闪卡复习')
                .fontSize(23)
                .fontWeight(FontWeight.Bold)
                .fontColor(Theme.text)
                .layoutWeight(1)
              Text('重新加载')
                .fontSize(13)
                .fontColor(Theme.primary)
                .onClick(() => {
                  this.loadDeck();
                })
            }
            .width('100%')
            .margin({ bottom: 6 })

            Text('共 ' + this.deck.total + ' 张 · 待复习 ' + this.deck.due_count + ' 张')
              .fontSize(12)
              .fontColor(Theme.subText)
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

            if (this.finished) {
              Column({ space: 12 }) {
                Text('本轮复习完成')
                  .fontSize(20)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(Theme.text)
                Text(this.lastMessage)
                  .fontSize(13)
                  .fontColor(Theme.subText)
                  .textAlign(TextAlign.Center)
                Button('再来一轮')
                  .height(42)
                  .backgroundColor(Theme.primary)
                  .fontColor('#FFFFFF')
                  .onClick(() => {
                    this.loadDeck();
                  })
                Button('返回更多')
                  .height(42)
                  .backgroundColor(Theme.card)
                  .fontColor(Theme.primary)
                  .border({ width: 1, color: Theme.border })
                  .onClick(() => {
                    this.onBack();
                  })
              }
              .width('100%')
              .padding(24)
              .backgroundColor(Theme.card)
              .borderRadius(18)
              .alignItems(HorizontalAlign.Center)
            } else {
              Text('第 ' + (this.index + 1) + ' / ' + this.deck.cards.length + ' 张')
                .fontSize(12)
                .fontColor(Theme.subText)
                .width('100%')
                .margin({ bottom: 10 })

              if (this.flipped) {
                this.CardBack(this.deck.cards[this.index])
              } else {
                this.CardFront(this.deck.cards[this.index])
              }

              if (this.lastMessage.length > 0) {
                Text(this.lastMessage)
                  .fontSize(12)
                  .fontColor(Theme.success)
                  .width('100%')
                  .margin({ top: 10 })
              }

              Row({ space: 10 }) {
                Button(this.reviewing ? '记录中…' : '没记住')
                  .height(46)
                  .fontSize(15)
                  .layoutWeight(1)
                  .backgroundColor('#FDECEC')
                  .fontColor(Theme.danger)
                  .enabled(!this.reviewing)
                  .onClick(() => {
                    this.review(false);
                  })
                Button(this.reviewing ? '记录中…' : '记住了')
                  .height(46)
                  .fontSize(15)
                  .layoutWeight(1)
                  .backgroundColor(Theme.primary)
                  .fontColor('#FFFFFF')
                  .enabled(!this.reviewing)
                  .onClick(() => {
                    this.review(true);
                  })
              }
              .width('100%')
              .margin({ top: 14 })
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

function emptyCard(): Flashcard {
  const value: Flashcard = {
    kp_id: 0,
    kp_name: '',
    weight: 0,
    mastery: 0,
    due: false,
    reason: '',
    retention_now: 0,
    stability_days: 0,
    days_to_target: 0
  };
  return value;
}