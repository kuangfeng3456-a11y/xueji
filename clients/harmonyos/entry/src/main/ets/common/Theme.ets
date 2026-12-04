/** 学迹客户端统一视觉与格式化工具。 */

export class Theme {
  static readonly bg: string = '#F5F7FB';
  static readonly card: string = '#FFFFFF';
  static readonly primary: string = '#2F6BFF';
  static readonly primaryLight: string = '#E8F0FF';
  static readonly text: string = '#111827';
  static readonly subText: string = '#6B7280';
  static readonly border: string = '#E5E7EB';
  static readonly danger: string = '#E5484D';
  static readonly success: string = '#1F9D55';
  static readonly warning: string = '#D97706';

  static statusColor(status: string): string {
    if (status === 'done' || status === 'ok' || status === 'verified') {
      return Theme.success;
    }
    if (status === 'skipped' || status === 'degraded' || status === 'warning') {
      return Theme.warning;
    }
    if (status === 'error' || status === 'failed' || status === 'high' || status === 'critical') {
      return Theme.danger;
    }
    if (status === 'pending' || status === 'active') {
      return Theme.primary;
    }
    return Theme.subText;
  }

  static riskColor(level: string): string {
    if (level === 'high' || level === 'critical') {
      return Theme.danger;
    }
    if (level === 'medium' || level === 'warning') {
      return Theme.warning;
    }
    if (level === 'low' || level === 'ok') {
      return Theme.success;
    }
    return Theme.subText;
  }

  static heatColor(level: number): string {
    if (level <= 0) {
      return '#EDF2F7';
    }
    if (level === 1) {
      return '#D6E4FF';
    }
    if (level === 2) {
      return '#A9C4FF';
    }
    if (level === 3) {
      return '#6E96FF';
    }
    return Theme.primary;
  }
}

export class Fmt {
  static dateAfter(days: number): string {
    const now: Date = new Date();
    const target: Date = new Date(now.getTime() + days * 24 * 60 * 60 * 1000);
    const month: number = target.getMonth() + 1;
    const day: number = target.getDate();
    const monthText: string = month < 10 ? '0' + month : '' + month;
    const dayText: string = day < 10 ? '0' + day : '' + day;
    return '' + target.getFullYear() + '-' + monthText + '-' + dayText;
  }

  static pct(value: number): string {
    const percent: number = Math.round(value * 1000) / 10;
    return '' + percent + '%';
  }

  static fixed(value: number, digits: number): string {
    return value.toFixed(digits);
  }

  static shortDate(value: string): string {
    if (value.length >= 10) {
      return value.substring(5, 10);
    }
    return value;
  }
}

@Component
export struct StateHint {
  @Prop message: string = '';
  @Prop loading: boolean = false;
  @Prop isError: boolean = false;

  build() {
    Column({ space: 12 }) {
      if (this.loading) {
        LoadingProgress()
          .width(40)
          .height(40)
          .color(Theme.primary)
      }
      Text(this.message)
        .fontSize(14)
        .fontColor(this.isError ? Theme.danger : Theme.subText)
        .textAlign(TextAlign.Center)
        .padding({ left: 24, right: 24 })
    }
    .width('100%')
    .padding(32)
    .justifyContent(FlexAlign.Center)
    .alignItems(HorizontalAlign.Center)
  }
}