/** 订阅消息授权 */
export type SubscribeResult = Record<string, 'accept' | 'reject'>

export interface NotifyAdapter {
  requestSubscribe(templateIds: string[]): Promise<SubscribeResult>
}
