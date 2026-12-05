/** 登录适配器：只负责拿到一次性 code，由后端换取身份（S2） */
export interface LoginResult {
  code: string
}

export interface AuthAdapter {
  login(): Promise<LoginResult>
}
