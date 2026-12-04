import { preferences } from '@kit.ArkData';
import { common } from '@kit.AbilityKit';

const STORE_NAME: string = 'xueji_store';
const KEY_TOKEN: string = 'access_token';
const KEY_GOAL: string = 'current_goal_id';
const KEY_NICKNAME: string = 'nickname';

/** 登录态、当前目标与服务地址的持久化（合并原 SessionStore 与 Store 的职责）。 */
export class Store {
  private static token: string = '';
  private static goalId: number = 0;
  private static nickname: string = '';
  private static apiBase: string = '';
  private static prefs: preferences.Preferences | null = null;
  private static initPromise: Promise<void> | null = null;

  static init(context: common.Context): void {
    if (Store.initPromise === null) {
      Store.initPromise = Store.doInit(context);
    }
  }

  private static async doInit(context: common.Context): Promise<void> {
    try {
      Store.prefs = await preferences.getPreferences(context, STORE_NAME);
      const tokenValue = await Store.prefs.get(KEY_TOKEN, '');
      Store.token = typeof tokenValue === 'string' ? tokenValue as string : '';
      const goalValue = await Store.prefs.get(KEY_GOAL, 0);
      Store.goalId = typeof goalValue === 'number' ? goalValue as number : 0;
      const nickValue = await Store.prefs.get(KEY_NICKNAME, '');
      Store.nickname = typeof nickValue === 'string' ? nickValue as string : '';
    } catch (err) {
      console.error('Store init failed: ' + JSON.stringify(err));
    }
    AppStorage.SetOrCreate('token', Store.token);
    AppStorage.SetOrCreate('currentGoalId', Store.goalId);
    AppStorage.SetOrCreate('nickname', Store.nickname);
  }

  static async ensureReady(): Promise<void> {
    if (Store.initPromise !== null) {
      await Store.initPromise;
    }
  }

  static getToken(): string {
    return Store.token;
  }

  static getCurrentGoalId(): number {
    return Store.goalId;
  }

  static getNickname(): string {
    return Store.nickname;
  }

  static async setToken(token: string, nickname: string): Promise<void> {
    Store.token = token;
    Store.nickname = nickname;
    AppStorage.SetOrCreate('token', token);
    AppStorage.SetOrCreate('nickname', nickname);
    if (Store.prefs !== null) {
      await Store.prefs.put(KEY_TOKEN, token);
      await Store.prefs.put(KEY_NICKNAME, nickname);
      await Store.prefs.flush();
    }
  }

  static async setCurrentGoalId(goalId: number): Promise<void> {
    Store.goalId = goalId;
    AppStorage.SetOrCreate('currentGoalId', goalId);
    if (Store.prefs !== null) {
      await Store.prefs.put(KEY_GOAL, goalId);
      await Store.prefs.flush();
    }
  }

  static async clearToken(): Promise<void> {
    Store.token = '';
    AppStorage.SetOrCreate('token', '');
    if (Store.prefs !== null) {
      await Store.prefs.delete(KEY_TOKEN);
      await Store.prefs.flush();
    }
  }

  static async clearAll(): Promise<void> {
    Store.token = '';
    Store.goalId = 0;
    Store.nickname = '';
    AppStorage.SetOrCreate('token', '');
    AppStorage.SetOrCreate('currentGoalId', 0);
    AppStorage.SetOrCreate('nickname', '');
    if (Store.prefs !== null) {
      await Store.prefs.delete(KEY_TOKEN);
      await Store.prefs.delete(KEY_GOAL);
      await Store.prefs.delete(KEY_NICKNAME);
      await Store.prefs.flush();
    }
  }
}
