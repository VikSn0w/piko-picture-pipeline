import { createContext, type ReactNode } from 'react'

/** The signed-in user's menu, supplied by AuthGate and drawn by the top bar (null when logins are off). */
export const AccountSlot = createContext<ReactNode>(null)
