import { http } from '@kit.NetworkKit';
import { common } from '@kit.AbilityKit';
import { fileIo } from '@kit.CoreFileKit';
import { preferences } from '@kit.ArkData';
import { router } from '@kit.ArkUI';
import { BusinessError } from '@kit.BasicServicesKit';
import { Store } from './Store';

/** 默认服务地址：本地启动 FastAPI（backend/run.py 默认 8000 端口）。 */
export const DEFAULT_BASE: string = 'http://127.0.0.1:8000';
const BASE_STORE_NAME: string = 'xueji_prefs';
const KEY_API_BASE: string = 'apiBase';
const TIMEOUT_MS: number = 20000;

let baseCache: preferences.Preferences | null = null;

async function baseStoreOf(context: common.Context): Promise<preferences.Preferences> {
  if (baseCache !== null) {
    return baseCache;
  }
  baseCache = await preferences.getPreferences(context, BASE_STORE_NAME);
  return baseCache;
}

export class ApiError extends Error {
  code: number;

  constructor(code: number, message: string) {
    super(message);
    this.code = code;
    this.name = 'ApiError';
  }
}

export class UploadFields {
  keys: string[] = [];
  values: string[] = [];

  put(key: string, value: string): void {
    this.keys.push(key);
    this.values.push(value);
  }
}

export function parseObject(text: string): Object {
  return JSON.parse(text) as Object;
}

export function parseObjectArray(text: string): Object[] {
  const value = JSON.parse(text) as Object;
  if (value instanceof Array) {
    return value as Object[];
  }
  return [];
}

export function readField(data: Object, key: string): string {
  const bag = data as Record<string, Object>;
  const value = bag[key];
  if (typeof value === 'string') {
    return value;
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return value.toString();
  }
  return '';
}

export function readObject(data: Object, key: string): Object | null {
  const bag = data as Record<string, Object>;
  const value = bag[key];
  if (value !== null && typeof value === 'object') {
    return value;
  }
  return null;
}

export function readArray(data: Object, key: string): Object[] {
  const bag = data as Record<string, Object>;
  const value = bag[key];
  if (value instanceof Array) {
    return value as Object[];
  }
  return [];
}

export function readStringArray(data: Object, key: string): string[] {
  const items = readArray(data, key);
  const out: string[] = [];
  for (let i = 0; i < items.length; i++) {
    const item = items[i];
    if (typeof item === 'string') {
      out.push(item as string);
    }
  }
  return out;
}

export function readBool(data: Object, key: string): boolean {
  const bag = data as Record<string, Object>;
  return bag[key] === true;
}

export function readNumber(data: Object, key: string): number {
  const bag = data as Record<string, Object>;
  const value = bag[key];
  if (typeof value === 'number') {
    return value as number;
  }
  if (typeof value === 'string') {
    const parsed = Number(value);
    if (!isNaN(parsed)) {
      return parsed;
    }
  }
  return 0;
}

export function jsonEscape(value: string): string {
  return value.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n').replace(/\r/g, '\\r');
}

function asText(result: string | Object | ArrayBuffer): string {
  if (typeof result === 'string') {
    return result as string;
  }
  if (result instanceof ArrayBuffer) {
    return '';
  }
  return JSON.stringify(result);
}

function errorDetail(text: string, code: number): string {
  try {
    const detail = readField(parseObject(text), 'detail');
    if (detail.length > 0) {
      return detail;
    }
  } catch (err) {
    return '请求失败（' + code + '）';
  }
  return '请求失败（' + code + '）';
}

/**
 * 统一 HTTP 客户端。
 * 静态方法（get / post / send）给业务页面用；
 * 实例方法（request / upload / saveBase）给拍题与口语页复用。
 */
export class ApiClient {
  private static context: common.Context | null = null;
  private static baseValue: string = DEFAULT_BASE;

  static init(context: common.Context): void {
    ApiClient.context = context;
    Store.init(context);
    ApiClient.loadBase(context);
  }

  private static async loadBase(context: common.Context): Promise<void> {
    try {
      const store = await baseStoreOf(context);
      const value = await store.get(KEY_API_BASE, DEFAULT_BASE);
      if (typeof value === 'string' && (value as string).length > 0) {
        ApiClient.baseValue = value as string;
      }
    } catch (err) {
      console.error('load base failed: ' + JSON.stringify(err));
    }
  }

  static getBase(): string {
    return ApiClient.baseValue;
  }

  static async setBase(context: common.Context, value: string): Promise<void> {
    const clean = value.trim().replace(/\/+$/, '');
    ApiClient.baseValue = clean.length > 0 ? clean : DEFAULT_BASE;
    try {
      const store = await baseStoreOf(context);
      await store.put(KEY_API_BASE, ApiClient.baseValue);
      await store.flush();
    } catch (err) {
      console.error('save base failed: ' + JSON.stringify(err));
    }
  }

  static joinBase(base: string, path: string): string {
    const root = base.replace(/\/+$/, '');
    if (path.startsWith('http')) {
      return path;
    }
    if (path.startsWith('/api')) {
      return root + path;
    }
    const suffix = path.startsWith('/') ? path : '/' + path;
    return root + '/api' + suffix;
  }

  static async get<T>(path: string): Promise<T> {
    const text = await ApiClient.send(http.RequestMethod.GET, path, '');
    return JSON.parse(text) as T;
  }

  static async post<T>(path: string, body?: Object): Promise<T> {
    const bodyText: string = body === undefined || body === null ? '' : JSON.stringify(body);
    const text = await ApiClient.send(http.RequestMethod.POST, path, bodyText);
    return JSON.parse(text) as T;
  }

  static async send(method: http.RequestMethod, path: string, bodyText: string): Promise<string> {
    await Store.ensureReady();
    if (ApiClient.context !== null) {
      await ApiClient.loadBase(ApiClient.context);
    }
    const client = http.createHttp();
    const token: string = Store.getToken();
    const header: Record<string, string> = {
      'Content-Type': 'application/json',
      'Accept': 'application/json'
    };
    if (token.length > 0) {
      header['Authorization'] = 'Bearer ' + token;
      header['X-Auth-Token'] = token;
    }
    const options: http.HttpRequestOptions = {
      method: method,
      header: header,
      connectTimeout: TIMEOUT_MS,
      readTimeout: TIMEOUT_MS,
      expectDataType: http.HttpDataType.STRING
    };
    if (bodyText.length > 0) {
      options.extraData = bodyText;
    }
    try {
      const response = await client.request(ApiClient.joinBase(ApiClient.baseValue, path), options);
      const text: string = asText(response.result);
      ApiClient.checkResponse(text, response.responseCode);
      return text;
    } catch (err) {
      throw ApiClient.toApiError(err);
    } finally {
      client.destroy();
    }
  }

  private static checkResponse(text: string, code: number): void {
    if (code === 401) {
      Store.clearToken();
      router.replaceUrl({ url: 'pages/LoginPage' }).catch(() => {
        console.error('redirect to login failed');
      });
      throw new ApiError(401, '登录已过期，请重新登录');
    }
    if (code < 200 || code >= 300) {
      throw new ApiError(code, errorDetail(text, code));
    }
    if (text.length === 0) {
      throw new ApiError(code, '服务端返回空数据');
    }
  }

  private static toApiError(err: Object): ApiError {
    if (err instanceof ApiError) {
      return err as ApiError;
    }
    const businessError: BusinessError = err as BusinessError;
    let message: string = '网络请求失败，请检查服务地址与网络连接';
    if (businessError.message !== undefined && businessError.message.length > 0) {
      message = businessError.message;
    }
    return new ApiError(-1, message);
  }

  static async uploadFile(context: common.Context, path: string, filePath: string, fileName: string,
    contentType: string, fields: UploadFields): Promise<string> {
    await Store.ensureReady();
    const client = http.createHttp();
    const token: string = Store.getToken();
    const header: Record<string, string> = {};
    if (token.length > 0) {
      header['Authorization'] = 'Bearer ' + token;
      header['X-Auth-Token'] = token;
    }
    const parts: Array<http.MultiFormData> = [{
      name: 'file',
      contentType: contentType,
      filePath: filePath,
      remoteFileName: fileName
    }];
    for (let i = 0; i < fields.keys.length; i++) {
      parts.push({
        name: fields.keys[i],
        contentType: 'text/plain',
        data: fields.values[i]
      });
    }
    try {
      const response = await client.request(
        ApiClient.joinBase(ApiClient.getBase(), path),
        {
          method: http.RequestMethod.POST,
          header: header,
          multiFormDataList: parts,
          connectTimeout: TIMEOUT_MS,
          readTimeout: 60000,
          expectDataType: http.HttpDataType.STRING
        }
      );
      const text: string = asText(response.result);
      ApiClient.checkResponse(text, response.responseCode);
      return text;
    } catch (err) {
      throw ApiClient.toApiError(err);
    } finally {
      client.destroy();
    }
  }

  /** 把媒体 uri 复制到应用缓存目录，供 multipart 上传使用。 */
  static copyUriToCache(context: common.Context, uri: string, fileName: string): string {
    const dest = context.cacheDir + '/' + fileName;
    const source = fileIo.openSync(uri, fileIo.OpenMode.READ_ONLY);
    const target = fileIo.openSync(dest, fileIo.OpenMode.CREATE | fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.TRUNC);
    const stat = fileIo.statSync(source.fd);
    const buffer = new ArrayBuffer(stat.size);
    fileIo.readSync(source.fd, buffer);
    fileIo.writeSync(target.fd, buffer);
    fileIo.closeSync(source);
    fileIo.closeSync(target);
    return dest;
  }

  // ---- 实例接口：保持拍题 / 口语 / 复盘 / 设置页的原有调用方式 ----

  context: common.Context;
  base: string = DEFAULT_BASE;
  token: string = '';
  goalId: string = '';

  constructor(context: common.Context) {
    this.context = context;
  }

  async load(): Promise<void> {
    await Store.ensureReady();
    await ApiClient.loadBase(this.context);
    this.base = ApiClient.getBase();
    this.token = Store.getToken();
    const goal = Store.getCurrentGoalId();
    this.goalId = goal > 0 ? goal.toString() : '';
  }

  async saveBase(value: string): Promise<void> {
    await ApiClient.setBase(this.context, value);
    this.base = ApiClient.getBase();
  }

  async saveToken(token: string, nickname: string): Promise<void> {
    this.token = token;
    await Store.setToken(token, nickname);
  }

  async saveGoal(goalId: string): Promise<void> {
    this.goalId = goalId;
    const numeric = Number(goalId);
    await Store.setCurrentGoalId(isNaN(numeric) ? 0 : numeric);
  }

  url(path: string): string {
    return ApiClient.joinBase(this.base, path);
  }

  async request(method: http.RequestMethod, path: string, body?: string): Promise<string> {
    await Store.ensureReady();
    const client = http.createHttp();
    const header: Record<string, string> = {
      'Content-Type': 'application/json'
    };
    if (this.token.length > 0) {
      header['Authorization'] = 'Bearer ' + this.token;
      header['X-Auth-Token'] = this.token;
    }
    try {
      const response = await client.request(this.url(path), {
        method: method,
        header: header,
        extraData: body,
        connectTimeout: 15000,
        readTimeout: 40000,
        expectDataType: http.HttpDataType.STRING
      });
      const text: string = asText(response.result);
      ApiClient.checkResponse(text, response.responseCode);
      return text;
    } catch (err) {
      throw ApiClient.toApiError(err);
    } finally {
      client.destroy();
    }
  }

  async upload(path: string, filePath: string, fileName: string, contentType: string,
    fields: UploadFields): Promise<string> {
    return ApiClient.uploadFile(this.context, path, filePath, fileName, contentType, fields);
  }

  copyUriToCache(uri: string, fileName: string): string {
    return ApiClient.copyUriToCache(this.context, uri, fileName);
  }

  asText(result: string | Object | ArrayBuffer): string {
    return asText(result);
  }
}
