export class NotImplementedError extends Error {
  constructor(capability: string) {
    super(`适配层 ${capability} 的 weapp 实现还没有完成`)
    this.name = 'NotImplementedError'
  }
}
