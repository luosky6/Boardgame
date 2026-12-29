import { defineConfig, type UserConfigExport } from '@tarojs/cli'
import TsconfigPathsPlugin from 'tsconfig-paths-webpack-plugin'
import { createHash } from 'node:crypto'
import path from 'node:path'
import devConfig from './dev'
import prodConfig from './prod'

// Taro 配置说明：https://docs.taro.zone/docs/config
/**
 * 开发时接口转发到哪里（ADR 0010）：默认本机后端；DEV_API_TARGET 设成 test 环境地址时，本机只跑前端、接口接到 test 环境。
 * test 环境有站点密码：转发时按 DEV_API_SITE_USER / DEV_API_SITE_PASSWORD 带上站点 Cookie（算法同 infra/nginx/40-site-auth.sh）。
 */
const API_TARGET = process.env.DEV_API_TARGET || 'http://localhost:8000'
const SITE_PASSWORD = process.env.DEV_API_SITE_PASSWORD
const SITE_COOKIE = SITE_PASSWORD
  ? `bg_site=${createHash('sha256')
      .update(`boardgame-site:${process.env.DEV_API_SITE_USER || 'boardgame'}:${SITE_PASSWORD}`)
      .digest('hex')}`
  : undefined
const apiProxy = { target: API_TARGET, changeOrigin: true, ...(SITE_COOKIE ? { headers: { Cookie: SITE_COOKIE } } : {}) }

/** 两端共用的门店地图（S14h）、徽章素材库（S18）、枚举中文名、多语言运行时，直接引用源码 */
const SHARED = [
  path.resolve(__dirname, '../../../packages/store-map'),
  path.resolve(__dirname, '../../../packages/badge-art'),
  path.resolve(__dirname, '../../../packages/labels'),
  path.resolve(__dirname, '../../../packages/i18n'),
  path.resolve(__dirname, '../../../packages/api-client/src'),
  path.resolve(__dirname, '../../../packages/design-tokens/src')
]

export default defineConfig<'webpack5'>(async (merge) => {
  const baseConfig: UserConfigExport<'webpack5'> = {
    projectName: 'miniapp',
    date: '2026-12-5',
    designWidth: 750,
    deviceRatio: { 640: 2.34 / 2, 750: 1, 375: 2, 828: 1.81 / 2 },
    sourceRoot: 'src',
    outputRoot: `dist/${process.env.TARO_ENV}`,
    plugins: [],
    defineConstants: {},
    // 前端可见的环境变量。给默认值，避免缺少 .env 文件时页面运行报错
    env: {
      TARO_APP_ADAPTER: JSON.stringify(process.env.TARO_APP_ADAPTER || 'mock'),
      TARO_APP_API_ORIGIN: JSON.stringify(process.env.TARO_APP_API_ORIGIN || ''),
      TARO_APP_ADMIN_URL: JSON.stringify(process.env.TARO_APP_ADMIN_URL || '/admin/')
    },
    // 定稿字体 Noto Sans SC：只给 H5 原样拷一份（样式表 + 按字符区间切好的 woff2），index.html 里 link 引入；
    // 不走 webpack（它会把字体地址改成本机路径），也不进微信小程序包（包体有上限，那边用系统字体）
    copy: {
      patterns:
        process.env.TARO_ENV === 'h5'
          ? [{ from: 'node_modules/@fontsource/noto-sans-sc', to: `dist/h5/fonts/noto-sans-sc`, ignore: ['**/*.woff', '**/*.md', '**/package.json', '**/*.scss', '**/LICENSE'] }]
          : [],
      options: {}
    },
    framework: 'react',
    compiler: 'webpack5',
    cache: { enable: false },
    mini: {
      // 工作区里的源码包（TypeScript）也要编译
      compile: { include: SHARED },
      postcss: {
        pxtransform: { enable: true, config: {} },
        cssModules: { enable: false, config: { namingPattern: 'module', generateScopedName: '[name]__[local]___[hash:base64:5]' } }
      },
      webpackChain(chain) {
        chain.resolve.plugin('tsconfig-paths').use(TsconfigPathsPlugin)
      }
    },
    h5: {
      compile: { include: SHARED },
      // H5 由 Nginx 挂在 /m/ 下（见 infra/nginx），开发时也用同一路径
      publicPath: '/m/',
      staticDirectory: 'static',
      router: { mode: 'hash' },
      devServer: {
        port: 10086,
        // 关掉压缩：否则 /api/v1/plt/stream（SSE）会被缓冲，实时信号到不了页面（S8a）
        compress: false,
        proxy: { '/api': apiProxy, '/health': apiProxy }
      },
      output: {
        filename: 'js/[name].[hash:8].js',
        chunkFilename: 'js/[name].[chunkhash:8].js'
      },
      miniCssExtractPluginOption: {
        ignoreOrder: true,
        filename: 'css/[name].[hash].css',
        chunkFilename: 'css/[name].[chunkhash].css'
      },
      postcss: {
        autoprefixer: { enable: true, config: {} },
        cssModules: { enable: false, config: { namingPattern: 'module', generateScopedName: '[name]__[local]___[hash:base64:5]' } }
      },
      webpackChain(chain) {
        chain.resolve.plugin('tsconfig-paths').use(TsconfigPathsPlugin)
      }
    }
  }
  if (process.env.NODE_ENV === 'development') {
    return merge({}, baseConfig, devConfig)
  }
  return merge({}, baseConfig, prodConfig)
})
