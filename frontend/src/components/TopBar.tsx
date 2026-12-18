import { Logo } from './Logo'
import { useContext } from 'react'
import { Sparkles, Images, Maximize, Pencil, ListOrdered, Cpu, Users } from 'lucide-react'
import type { GPU } from '../types'
import { AccountSlot } from '../account'

const nav = [
  { id: 'create', title: 'Create', icon: Sparkles },
  { id: 'gallery', title: 'Gallery', icon: Images },
  { id: 'personas', title: 'Personas', icon: Users },
  { id: 'edit', title: 'Edit', icon: Pencil },
  { id: 'upscale', title: 'Upscale', icon: Maximize },
  { id: 'queue', title: 'Queue', icon: ListOrdered }
]

export { nav }

const GIB = 1024

export function TopBar({ page, setPage, activeCount, gpu, connected }: {
  page: string
  setPage: (page: string) => void
  activeCount: number
  gpu: GPU
  connected: boolean
}) {
  const account = useContext(AccountSlot)
  const used = gpu.memory_used || 0
  const total = gpu.memory_total || 0
  const percent = total ? Math.round(100 * used / total) : 0

  return (
    <header className="topbar">
      <div className="brand">
        <Logo/>
        <span className="brand-name">Piko Picture Pipeline</span>
      </div>

      <nav className="tabs" aria-label="Sections">
        {nav.map(({ id, title, icon: Icon }) => (
          <button key={id} className="tab" aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}>
            <Icon size={16}/>{title}
            {id === 'queue' && activeCount > 0 && <span className="count">{activeCount}</span>}
          </button>
        ))}
      </nav>

      <div className="topbar-end">
        {!connected && <span className="live-off" role="status">Reconnecting…</span>}

        <button className="gpu-chip" popoverTarget="gpu-popover" aria-label="GPU status">
          <i className={'dot ' + (gpu.online ? 'online' : 'offline')}/>
          RTX 4090
          {gpu.online && <span className="num">{percent}%</span>}
        </button>

        <div id="gpu-popover" popover="auto" className="gpu-popover">
          <h3><Cpu size={16}/> RTX 4090</h3>
          <p className="status">{gpu.online ? 'Connected to the GPU machine' : 'GPU machine unreachable'}</p>
          <div className="gpu-stats">
            <div><span>Temperature</span><b>{gpu.temperature ?? '—'}{gpu.temperature != null && '°C'}</b></div>
            <div><span>Power</span><b>{gpu.power != null ? `${gpu.power.toFixed(0)} W` : '—'}</b></div>
          </div>
          <div className="meter-label"><span>VRAM</span><span>{(used / GIB).toFixed(1)} / {(total / GIB).toFixed(1)} GiB</span></div>
          <div className="meter" role="meter" aria-label="VRAM in use" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
            <div style={{ width: `${percent}%` }}/>
          </div>
        </div>

        {account}
      </div>
    </header>
  )
}
