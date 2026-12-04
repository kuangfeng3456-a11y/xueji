import { router } from '@kit.ArkUI';
import { ApiClient, ApiError } from '../common/ApiClient';
import {
  IntegrationItem,
  IntegrationsResponse,
  MetaResponse,
  emptyIntegrations,
  emptyMeta
} from '../common/Models';
import { Theme, StateHint } from '../common/Theme';

@Entry
@Component
struct IntegrationsPage {
  onBack: () => void = () => {
    router.back();
  };

  @State integrations: IntegrationsResponse = emptyIntegrations();
  @State meta: MetaResponse = emptyMeta();
  @State loading: boolean = true;
  @State error: string = '';

  aboutToAppear(): void {
    this.loadAll();
  }

  async loadAll(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      const integrations: IntegrationsResponse = await ApiClient.get<IntegrationsResponse>(
        '/integrations'
      );
      const meta: MetaResponse = await ApiClient.get<MetaResponse>('/meta');
      this.integrations = integrations;
      this.meta = meta;
    } catch (err) {
      const apiError = err as ApiError;
      this.error = apiError.message !== undefined ? apiError.message : '加载失败';
    } finally {
      this.loading = false;
    }
  }

  statusText(item: IntegrationItem): string {
    if (item.status !== undefined && item.status !== null && item.status.length > 0) {
      return item.status;
    }
    return item.configured ? 'configured' : 'not_configured';
  }

  @Builder
  ItemRow(item: IntegrationItem) {
    Column({ space: 6 }) {
      Row() {
        Text(item.name)
          .fontSize(14)
          .fontWeight(FontWeight.Medium)
          .fontColor(Theme.text)
          .layoutWeight(1)
        Text(item.configured ? '已配置' : '未配置')
          .fontSize(10)
          .fontColor(item.configured ? Theme.success : Theme.subText)
          .padding({ left: 7, right: 7, top: 2, bottom: 2 })
          .backgroundColor(item.configured ? '#E8F8EF' : Theme.bg)
          .borderRadius(5)
        Text(this.statusText(item))
          .fontSize(10)
          .fontColor(Theme.statusColor(this.statusText(item)))
          .margin({ left: 6 })
      }
      .width('100%')
      Text(item.type + ' · ' + item.detail)
        .fontSize(11)
        .fontColor(Theme.subText)
        .width('100%')
        .lineHeight(17)
    }
    .width('100%')
    .padding(12)
    .backgroundColor(Theme.card)
    .borderRadius(12)
    .margin({ bottom: 8 })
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
        StateHint({ loading: true, message: '正在读取系统接入状态…' })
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
      } else {
        Scroll() {
          Column() {
            Row() {
              Text('系统接入')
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

            Column({ space: 6 }) {
              Row() {
                Text(this.meta.app)
                  .fontSize(16)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(Theme.text)
                  .layoutWeight(1)
                Text('v' + this.meta.version)
                  .fontSize(12)
                  .fontColor(Theme.subText)
              }
              .width('100%')
              Row() {
                Text('LLM')
                  .fontSize(12)
                  .fontColor(Theme.subText)
                Text(this.meta.llm_enabled ? '已启用' : '未启用')
                  .fontSize(12)
                  .fontColor(this.meta.llm_enabled ? Theme.success : Theme.warning)
                  .margin({ left: 8 })
                Blank()
                Text(this.meta.llm_model !== undefined ? this.meta.llm_model : '—')
                  .fontSize(12)
                  .fontColor(Theme.text)
              }
              .width('100%')
              Row() {
                Text('缓存')
                  .fontSize(12)
                  .fontColor(Theme.subText)
                Blank()
                Text(this.meta.cache_backend)
                  .fontSize(12)
                  .fontColor(Theme.text)
              }
              .width('100%')
              Row() {
                Text('华为云')
                  .fontSize(12)
                  .fontColor(Theme.subText)
                Blank()
                Text('OCR ' + this.meta.huawei_cloud.ocr + ' · SIS ' + this.meta.huawei_cloud.sis + ' · OBS ' + this.meta.huawei_cloud.obs)
                  .fontSize(11)
                  .fontColor(Theme.text)
              }
              .width('100%')
              if (this.meta.skills.length > 0) {
                Text('技能：' + this.meta.skills.join(' · '))
                  .fontSize(11)
                  .fontColor(Theme.subText)
                  .width('100%')
              }
            }
            .width('100%')
            .padding(16)
            .backgroundColor(Theme.card)
            .borderRadius(16)
            .margin({ bottom: 14 })

            Text('接入项')
              .fontSize(15)
              .fontWeight(FontWeight.Medium)
              .fontColor(Theme.text)
              .width('100%')
              .margin({ bottom: 10 })

            Text('总体 ' + this.integrations.status + ' · 已配置 ' + this.integrations.configured_count + ' / ' + this.integrations.total + ' · 降级 ' + this.integrations.degraded_count)
              .fontSize(12)
              .fontColor(Theme.subText)
              .width('100%')
              .margin({ bottom: 10 })

            if (this.integrations.items.length === 0) {
              Text('暂无接入项')
                .fontSize(13)
                .fontColor(Theme.subText)
                .width('100%')
                .padding(16)
                .backgroundColor(Theme.card)
                .borderRadius(14)
                .margin({ bottom: 14 })
            } else {
              ForEach(this.integrations.items, (item: IntegrationItem) => {
                this.ItemRow(item)
              }, (item: IntegrationItem) => item.key)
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