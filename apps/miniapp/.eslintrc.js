// 硬性规则 6：平台接口（wx.*、Taro.* 的平台 API）只能在 src/adapters/ 里调用。
// 页面可以从 @tarojs/taro 导入 use* 生命周期钩子，其余一律经过 @/adapters。
const PLATFORM_MESSAGE = '平台接口只能在 src/adapters/ 中调用，请改用 @/adapters（CLAUDE.md 硬性规则 6）'

module.exports = {
  root: true,
  extends: ['taro/react'],
  rules: {
    'react/jsx-uses-react': 'off',
    'react/react-in-jsx-scope': 'off',
    'no-restricted-globals': ['error', { name: 'wx', message: PLATFORM_MESSAGE }],
    'no-restricted-syntax': [
      'error',
      { selector: "MemberExpression[object.name='wx']", message: PLATFORM_MESSAGE },
      { selector: "ImportDeclaration[source.value='@tarojs/taro'] > ImportDefaultSpecifier", message: PLATFORM_MESSAGE },
      { selector: "ImportDeclaration[source.value='@tarojs/taro'] > ImportNamespaceSpecifier", message: PLATFORM_MESSAGE },
      {
        selector: "ImportDeclaration[source.value='@tarojs/taro'][importKind!='type'] > ImportSpecifier[imported.name!=/^use[A-Z]/]",
        message: PLATFORM_MESSAGE
      }
    ]
  },
  overrides: [
    {
      files: ['src/adapters/**'],
      rules: { 'no-restricted-globals': 'off', 'no-restricted-syntax': 'off' }
    }
  ]
}
