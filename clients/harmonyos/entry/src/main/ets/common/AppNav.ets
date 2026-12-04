import { router } from '@kit.ArkUI';
import { Theme } from './Theme';

/** 详情页底部返回条：主功能已合并到 Index 的五个标签页。 */
@Component
export struct AppNav {
  @Prop current: string = '';

  build() {
    Row({ space: 12 }) {
      Button('返回')
        .layoutWeight(1)
        .height(40)
        .fontSize(14)
        .backgroundColor(Theme.card)
        .fontColor(Theme.text)
        .borderRadius(10)
        .border({ width: 1, color: Theme.border })
        .onClick(() => {
          router.back();
        })
    }
    .width('100%')
    .padding({ left: 16, right: 16, top: 8, bottom: 12 })
    .backgroundColor(Theme.bg)
  }
}