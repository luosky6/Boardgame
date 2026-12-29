// 页面和分包。除带底部标签栏的页面外，二级页面的 index.config 都开 navigationStyle: 'default'，H5 也显示带返回的导航栏（S14h-AC-17）。
// 原生 tabBar 只能有一套且必须在主包，所以顾客端和店员端各用自定义标签栏（components/TabBar）。
export default defineAppConfig({
  pages: ['pages/index/index'],
  subPackages: [
    {
      root: 'customer',
      name: 'customer',
      pages: [
        'C01Home/index',
        'C02Games/index',
        'C03Game/index',
        'C04Wishlist/index',
        'C10Party/index',
        'PartyDetail/index',
        'ReserveNew/index',
        'PartyNew/index',
        'C11Me/index',
        'C12Member/index',
        'C13Bills/index',
        'C14Data/index',
        'C16Coupons/index',
        'C17Rentals/index',
        'C18Matches/index',
        'C19AllGames/index',
        'C20Upcoming/index',
        'C21Points/index',
        'C22Badges/index',
        'C23Rules/index',
        'C24Score/index',
        'C05Table/index',
        'C06Play/index',
        'C07Pay/index',
        'C08PayResult/index',
        'C09Order/index',
        'C15Login/index',
        'InviteConfirm/index'
      ]
    },
    {
      root: 'staff',
      name: 'staff',
      pages: [
        'S01Tables/index',
        'S02Register/index',
        'S03Session/index',
        'S05Games/index',
        'S06Copy/index',
        'S07Checkout/index',
        'S09More/index',
        'S08Messages/index',
        'S10Order/index',
        'S10Reservations/index',
        'S11Checklist/index',
        'S12Handover/index',
        'S13Register/index',
        'S14Work/index',
        'S15Rentals/index',
        'S16Inspections/index',
        'S17Redeem/index',
        'S18Rules/index',
        'S19Score/index',
        'AdminLoginConfirm/index',
        'IdentityResult/index'
      ]
    },
    {
      root: 'manager',
      name: 'manager',
      pages: ['M01Overview/index', 'M02Games/index', 'M03Members/index', 'M04More/index']
    }
  ],
  window: {
    backgroundTextStyle: 'light',
    backgroundColor: '#F4F6FA',
    navigationBarBackgroundColor: '#fff',
    navigationBarTitleText: '桌游店',
    navigationBarTextStyle: 'black'
  }
})
