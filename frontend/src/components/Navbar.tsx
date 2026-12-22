// ai: claude-sonnet-4-6 | 2026-06-18
import { NavLink } from 'react-router-dom'
import { Home, Package, Receipt, ShoppingCart } from 'lucide-react'

const links = [
  { to: '/', label: 'Dashboard', icon: Home },
  { to: '/items', label: 'Items', icon: Package },
  { to: '/receipts', label: 'Receipts', icon: Receipt },
  { to: '/shopping-lists', label: 'Lists', icon: ShoppingCart },
]

export default function Navbar() {
  return (
    <header className="bg-costco-blue border-b-4 border-costco-red shadow-md">
      {/* ai: claude-sonnet-5-5 | 2026-12-22 */}
      {/* Phones: the wordmark on one row and the four tabs on a second, equal-width row with
          the icon above its label (before, three tabs were cut off past the screen edge).
          From the sm breakpoint up it is the single 4rem row it always was. */}
      <div className="max-w-7xl mx-auto px-4 flex flex-wrap items-center gap-x-6 gap-y-2 py-2 sm:py-0 sm:h-16">
        {/* Logo / brand */}
        {/* ai: claude-sonnet-5-5 | 2026-12-22 */}
        {/* Red lettering on blue is only 2.5:1, so, like Costco's own logo, the wordmark sits on a
            white panel: red on white is 4.7:1. */}
        <div className="flex items-center shrink-0 bg-white rounded px-2.5 py-1 font-extrabold text-lg tracking-wide">
          <span className="text-costco-red">COSTCO</span>
          <span className="text-costco-blue ml-1.5">PRICES</span>
        </div>

        {/* Nav links */}
        <nav className="flex w-full sm:w-auto items-center gap-1 sm:ml-4">
          {links.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex flex-1 sm:flex-none flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 px-2 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-white text-costco-red'
                    : 'text-white/90 hover:text-white hover:bg-white/10'
                }`
              }
            >
              <Icon className="w-4 h-4" />
              {label}
            </NavLink>
          ))}
        </nav>
      </div>
    </header>
  )
}
