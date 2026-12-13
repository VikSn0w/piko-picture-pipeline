export type SeedMode = 'different' | 'same'

const KEY = 'pony-studio.seed-mode'

/** How a batch of several images gets its seeds. Remembered on this device. */
export function loadSeedMode(): SeedMode {
  try {
    return localStorage.getItem(KEY) === 'same' ? 'same' : 'different'
  } catch {
    return 'different'
  }
}

export function saveSeedMode(mode: SeedMode) {
  try {
    localStorage.setItem(KEY, mode)
  } catch {
    // Storage disabled: the choice just lasts for this session.
  }
}

export const randomSeed = () => crypto.getRandomValues(new Uint32Array(1))[0] % 2147483648
