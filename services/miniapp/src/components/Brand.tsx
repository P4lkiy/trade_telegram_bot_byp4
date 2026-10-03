import logo from '../assets/veyro-logo.svg'
import lightLogo from '../assets/veyro-logo-light.svg'

export function Brand({
  className = '',
  light = false,
}: {
  className?: string
  light?: boolean
}) {
  return (
    <img
      className={['brand-logo', className].filter(Boolean).join(' ')}
      src={light ? lightLogo : logo}
      alt="VEYRO"
      width={162}
      height={48}
      decoding="async"
    />
  )
}
