/** 登录适配器：只负责拿到一次性 code，由后端换取身份（S2） */
export interface LoginResult {
  code: string
}

export interface AuthAdapter {
  login(): Promise<LoginResult>
  /** 用户主动授权手机号，拿到一次性 code 交给后端换取；用户拒绝时返回 null */
  getPhoneCode(): Promise<string | null>
}
