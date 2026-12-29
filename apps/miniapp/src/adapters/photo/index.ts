/** 拍照或从相册选一张。返回缩小后的 JPEG（data URL）；用户取消、图片用不了时返回 undefined（已经提示过）。 */
export interface PhotoAdapter {
  pick(): Promise<string | undefined>
}
