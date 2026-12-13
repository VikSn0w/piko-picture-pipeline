import { BookMarked, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import type { Settings } from '../types'
import { checkpointShort } from '../services/checkpoints'
import { deleteRecipe, listRecipes, saveRecipe, type Recipe } from '../services/recipes'
import { apiErrorMessage } from '../services/revisions'

/** Named sets of settings: apply one with a click, save the current ones under a name. */
export function RecipePanel({ settings, onApply, disabled }: {
  settings: Settings
  onApply: (recipe: Recipe) => void
  disabled: boolean
}) {
  const [recipes, setRecipes] = useState<Recipe[]>([])
  const [name, setName] = useState('')
  const [problem, setProblem] = useState('')
  const [saved, setSaved] = useState('')

  const load = useCallback((signal: AbortSignal) => {
    listRecipes(signal).then(items => { if (!signal.aborted) setRecipes(items) }).catch(() => { /* older backend: no list */ })
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  async function save() {
    setProblem('')
    setSaved('')
    try {
      await saveRecipe(name.trim(), settings)
      setSaved(`Saved “${name.trim()}”`)
      setName('')
      load(new AbortController().signal)
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not save the recipe.'))
    }
  }

  async function remove(recipe: Recipe) {
    setProblem('')
    try {
      await deleteRecipe(recipe.id)
      setRecipes(items => items.filter(item => item.id !== recipe.id))
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not delete the recipe.'))
    }
  }

  return (
    <details className="tool-row recipe-panel">
      <summary><BookMarked size={16}/> Recipes{recipes.length > 0 && <span className="badge">{recipes.length}</span>}</summary>
      <div className="tool-body">
        {recipes.length > 0 && <ul className="recipe-list">
          {recipes.map(recipe => (
            <li key={recipe.id}>
              <button type="button" disabled={disabled} onClick={() => onApply(recipe)} title="Apply these settings">
                <b>{recipe.name}</b>
                <small>{[recipe.settings.model ? checkpointShort(recipe.settings.model) : null,
                  recipe.settings.width && recipe.settings.height ? `${recipe.settings.width}×${recipe.settings.height}` : null,
                  recipe.settings.loras?.length ? `${recipe.settings.loras.length} LoRA` : null].filter(Boolean).join(' · ')}</small>
              </button>
              <button type="button" className="icon ghost" aria-label={`Delete recipe ${recipe.name}`} onClick={() => void remove(recipe)}><Trash2 size={14}/></button>
            </li>
          ))}
        </ul>}
        <div className="recipe-save">
          <input value={name} maxLength={60} placeholder="Name this setup…" aria-label="Recipe name"
            onChange={e => setName(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && name.trim()) void save() }}/>
          <button type="button" className="secondary" disabled={disabled || !name.trim()} onClick={() => void save()}>Save current</button>
        </div>
        <small className="field-hint">Saves the model, size, steps, sampler, LoRAs and prompt shown now (not the seed).</small>
        {saved && <small role="status">{saved}</small>}
        {problem && <small role="alert" className="error">{problem}</small>}
      </div>
    </details>
  )
}
