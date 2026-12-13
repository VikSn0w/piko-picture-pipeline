/** The P³ mark ("Moduli"): a P on a 5×7 grid of rounded modules and a lighter ³ on a 3×5 grid. Source: docs/brand/logo. */
export function Logo({ size = 28 }: { size?: number }) {
  const [, , w, h] = '0 0 76.8 82'.split(' ').map(Number)
  return (
    <svg className="logo" viewBox="0 0 76.8 82" width={size * w / h} height={size} aria-hidden="true" focusable="false">
      <rect x="0.00" y="0.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="12.00" y="0.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="24.00" y="0.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="36.00" y="0.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="0.00" y="12.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="48.00" y="12.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="0.00" y="24.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="48.00" y="24.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="0.00" y="36.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="12.00" y="36.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="24.00" y="36.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="36.00" y="36.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="0.00" y="48.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="0.00" y="60.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="0.00" y="72.00" width="10.00" height="10.00" rx="2.80" fill="#805DDF"/>
      <rect x="61.00" y="0.00" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="66.60" y="0.00" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="72.20" y="0.00" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="72.20" y="5.60" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="66.60" y="11.20" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="72.20" y="11.20" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="72.20" y="16.80" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="61.00" y="22.40" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="66.60" y="22.40" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
      <rect x="72.20" y="22.40" width="4.60" height="4.60" rx="1.30" fill="#B39FFF"/>
    </svg>
  )
}
