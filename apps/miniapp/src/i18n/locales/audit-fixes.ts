import type { Dict } from '@boardgame/i18n'

/** S22 逐页审核补充的词条（小程序） */
const dict: Dict = {
  // 对话框按钮（H5 限 4 个汉字 / 8 个英文字符，日文假名按汉字算，所以日文用短写法）
  '取消|btn': ['Cancel', '取消'],
  '确定|btn': ['OK', 'OK'],
  '成功|btn': ['Pass', '成功'],
  '失败|btn': ['Fail', '失敗'],
  二楼: ['2F', '2階'],
  '，': [', ', '、'],
  三楼: ['3F', '3階'],
  '{{label}}：{{value}}': ['{{label}}: {{value}}', '{{label}}：{{value}}']
}
export default dict
