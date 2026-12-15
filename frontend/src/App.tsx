import SubmitClaim from './components/SubmitClaim'
import ClaimLookup from './components/ClaimLookup'
import PolicyRules from './components/PolicyRules'
import { useState } from 'react'
import {
  ShieldCheck,
  LayoutDashboard,
  FilePlus,
  Search,
  BookOpen,
  CircleCheck,
  Receipt,
  ArrowRight,
  Sparkles,
} from 'lucide-react'

function App() {
  const [activePage, setActivePage] = useState('Dashboard')

  const navigation = [
    { name: 'Dashboard', icon: LayoutDashboard },
    { name: 'Submit Claim', icon: FilePlus },
    { name: 'Claim Lookup', icon: Search },
    { name: 'Policy Rules', icon: BookOpen },
  ]

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col md:flex-row">

      {/* Sidebar */}
      <aside className="w-full md:w-64 bg-slate-950 text-white p-6 flex flex-col md:min-h-screen">

        <div className="flex items-center gap-3 mb-10">
          <div className="bg-blue-600 p-3 rounded-xl">
            <ShieldCheck size={26} />
          </div>
          <div>
            <h1 className="text-lg font-bold">ClaimGuard AI</h1>
            <p className="text-xs text-slate-400">
              Expense Intelligence
            </p>
          </div>
        </div>

        <p className="text-xs text-slate-500 font-semibold mb-4">
          WORKSPACE
        </p>

        <nav className="space-y-2">
          {navigation.map(({ name, icon: Icon }) => (
            <button
              key={name}
              onClick={() => setActivePage(name)}
              className={`w-full flex items-center gap-3 px-4 py-3 rounded-lg text-sm transition ${
                activePage === name
                  ? 'bg-blue-600 text-white'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-white'
              }`}
            >
              <Icon size={19} />
              {name}
            </button>
          ))}
        </nav>

        <div className="mt-auto pt-10">
          <div className="border border-slate-800 rounded-xl p-4">
            <div className="flex items-center gap-2 text-blue-400">
              <Sparkles size={17} />
              <span className="text-sm font-semibold">
                AI Powered
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-2">
              Intelligent expense verification and policy compliance.
            </p>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 min-w-0">

        <header className="bg-white border-b border-slate-200 px-8 py-5 flex justify-between items-center">
          <div>
            <h2 className="text-xl font-bold">{activePage}</h2>
            <p className="text-sm text-slate-500">
              Expense Claim Management System
            </p>
          </div>

          <div className="bg-blue-50 text-blue-700 px-4 py-2 rounded-full flex items-center gap-2 text-sm">
            <ShieldCheck size={16} />
            ClaimGuard
          </div>
        </header>

        <div className="p-6 md:p-8">

          {activePage === 'Dashboard' ? (
            <>
              {/* Welcome banner */}
              <div className="bg-gradient-to-r from-slate-900 to-blue-800 rounded-2xl p-8 text-white mb-8">
                <div className="flex items-center gap-2 text-blue-200 mb-4">
                  <Sparkles size={18} />
                  AI-POWERED EXPENSE MANAGEMENT
                </div>

                <h2 className="text-3xl font-bold mb-3">
                  Smarter claims. Faster decisions.
                </h2>

                <p className="text-blue-100 max-w-xl mb-6">
                  Automatically extract receipt information,
                  validate reimbursement policies and generate
                  transparent expense decisions.
                </p>

                <button
                  onClick={() => setActivePage('Submit Claim')}
                  className="bg-white text-blue-800 px-5 py-3 rounded-lg font-semibold flex items-center gap-2 hover:bg-blue-50"
                >
                  Submit New Claim
                  <ArrowRight size={18} />
                </button>
              </div>

              {/* Feature cards */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                {[
                  {
                    title: 'Receipt Extraction',
                    description: 'Extract vendor, amount, date, GST and expense category.',
                    icon: Receipt,
                  },
                  {
                    title: 'Policy Validation',
                    description: 'Check expenses against reimbursement policies.',
                    icon: ShieldCheck,
                  },
                  {
                    title: 'Automated Decisions',
                    description: 'Approve, reject or request additional information.',
                    icon: CircleCheck,
                  },
                ].map(({ title, description, icon: Icon }) => (
                  <div
                    key={title}
                    className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm"
                  >
                    <div className="bg-blue-50 text-blue-600 p-3 rounded-xl w-fit mb-4">
                      <Icon size={24} />
                    </div>

                    <h3 className="font-bold text-lg mb-2">
                      {title}
                    </h3>

                    <p className="text-sm text-slate-500">
                      {description}
                    </p>
                  </div>
                ))}
              </div>
            </>
          ) : activePage === 'Submit Claim' ? (
              <SubmitClaim />
            ) : activePage === 'Claim Lookup' ? (
              <ClaimLookup />
            ) : activePage === 'Policy Rules' ? (
              <PolicyRules />
            ) : (
              <div className="bg-white rounded-xl border border-slate-200 p-10 text-center">
              <h2 className="text-2xl font-bold mb-3">
                {activePage}
              </h2>
              <p className="text-slate-500">
                This module is under development.
              </p>
            </div>
          )}

        </div>
      </main>
    </div>
  )
}

export default App
