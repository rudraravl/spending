import { Check, Loader2, Minus } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { CategoryOut, SubcategoryOut, TagOut } from '../../types'
import type { TransactionBulkUpdate } from '../../api/transactions'
import type { TransactionRow } from './types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'

const KEEP = 'keep'

/** on: every selected row has the tag; off: none do; mixed: some do (left as is unless changed). */
type TagState = 'on' | 'off' | 'mixed'

function parseTagNames(s: string): string[] {
  return s ? s.split(',').map((x) => x.trim()).filter(Boolean) : []
}

export type BulkEditDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  rows: TransactionRow[]
  categories: CategoryOut[]
  subcategoriesByCategory: Record<number, SubcategoryOut[]>
  tags: TagOut[]
  /** Disabled while another save is in flight. */
  busy: boolean
  pending: boolean
  onApply: (change: Omit<TransactionBulkUpdate, 'transaction_ids'>) => Promise<boolean>
}

export default function BulkEditDialog(props: BulkEditDialogProps) {
  return (
    <Dialog open={props.open} onOpenChange={props.onOpenChange}>
      <DialogContent className="sm:max-w-md">
        {/* Remount on open so each session starts from the current selection. */}
        {props.open ? <BulkEditForm {...props} /> : null}
      </DialogContent>
    </Dialog>
  )
}

function BulkEditForm({
  onOpenChange,
  rows,
  categories,
  subcategoriesByCategory,
  tags,
  busy,
  pending,
  onApply,
}: BulkEditDialogProps) {
  const [categoryId, setCategoryId] = useState<string>(KEEP)
  const [subcategoryId, setSubcategoryId] = useState<string>('')
  const [tagFilter, setTagFilter] = useState('')

  // Starting state of each tag across the selected rows.
  const initialTagStates = useMemo(() => {
    const counts = new Map<string, number>()
    for (const r of rows) for (const name of new Set(parseTagNames(r.Tags))) counts.set(name, (counts.get(name) ?? 0) + 1)
    const states = new Map<number, TagState>()
    for (const t of tags) {
      const n = counts.get(t.name) ?? 0
      states.set(t.id, n === 0 ? 'off' : n === rows.length ? 'on' : 'mixed')
    }
    return states
  }, [rows, tags])
  const [tagStates, setTagStates] = useState(initialTagStates)

  const subs = categoryId === KEEP ? [] : subcategoriesByCategory[Number(categoryId)] ?? []

  const pickCategory = (v: string) => {
    setCategoryId(v)
    setSubcategoryId(v === KEEP ? '' : String(subcategoriesByCategory[Number(v)]?.[0]?.id ?? ''))
  }

  const cycleTag = (id: number) => {
    setTagStates((prev) => {
      const cur = prev.get(id) ?? 'off'
      // Mixed tags can be cycled back to mixed (leave as is); others just toggle.
      const next: TagState =
        cur === 'on' ? 'off' : cur === 'off' ? (initialTagStates.get(id) === 'mixed' ? 'mixed' : 'on') : 'on'
      return new Map(prev).set(id, next)
    })
  }

  const addTagIds = tags.filter((t) => tagStates.get(t.id) === 'on' && initialTagStates.get(t.id) !== 'on').map((t) => t.id)
  const removeTagIds = tags
    .filter((t) => tagStates.get(t.id) === 'off' && initialTagStates.get(t.id) !== 'off')
    .map((t) => t.id)
  const changesCategory = categoryId !== KEEP && subcategoryId !== ''
  const hasChanges = changesCategory || addTagIds.length > 0 || removeTagIds.length > 0

  const visibleTags = useMemo(() => {
    const needle = tagFilter.trim().toLowerCase()
    return tags.filter((t) => t.name.toLowerCase().includes(needle))
  }, [tags, tagFilter])

  const apply = async () => {
    const ok = await onApply({
      ...(changesCategory ? { category_id: Number(categoryId), subcategory_id: Number(subcategoryId) } : {}),
      add_tag_ids: addTagIds,
      remove_tag_ids: removeTagIds,
    })
    if (ok) onOpenChange(false)
  }

  const summary = [
    changesCategory ? 'category' : null,
    addTagIds.length ? `+${addTagIds.length} tag${addTagIds.length === 1 ? '' : 's'}` : null,
    removeTagIds.length ? `−${removeTagIds.length} tag${removeTagIds.length === 1 ? '' : 's'}` : null,
  ].filter(Boolean)

  return (
    <>
      <DialogHeader>
        <DialogTitle>
          Edit {rows.length} transaction{rows.length === 1 ? '' : 's'}
        </DialogTitle>
        <DialogDescription>Only the fields you change are applied. Everything else stays as it is.</DialogDescription>
      </DialogHeader>

      <div className="space-y-5">
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2">
            <Label>Category</Label>
            <Select value={categoryId} onValueChange={pickCategory}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={KEEP}>Keep current</SelectItem>
                {categories.map((c) => (
                  <SelectItem key={c.id} value={String(c.id)}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>Subcategory</Label>
            <Select value={subcategoryId} onValueChange={setSubcategoryId} disabled={categoryId === KEEP}>
              <SelectTrigger>
                <SelectValue placeholder={categoryId === KEEP ? 'Keep current' : 'Pick one'} />
              </SelectTrigger>
              <SelectContent>
                {subs.map((s) => (
                  <SelectItem key={s.id} value={String(s.id)}>
                    {s.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
        {changesCategory ? (
          <p className="-mt-3 text-xs text-muted-foreground">Transfers keep their category; tags still apply to them.</p>
        ) : null}

        <div className="space-y-2">
          <div className="flex items-baseline justify-between">
            <Label>Tags</Label>
            <span className="text-xs text-muted-foreground">Click to add or remove</span>
          </div>
          {tags.length > 8 ? (
            <Input
              placeholder="Filter tags…"
              className="h-8 text-xs"
              value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value)}
            />
          ) : null}
          <div className="max-h-56 overflow-y-auto rounded-md border p-1">
            {tags.length === 0 ? (
              <p className="py-3 text-center text-xs text-muted-foreground">No tags yet. Create them in Settings.</p>
            ) : visibleTags.length === 0 ? (
              <p className="py-3 text-center text-xs text-muted-foreground">No tags match.</p>
            ) : (
              visibleTags.map((t) => {
                const state = tagStates.get(t.id) ?? 'off'
                const changed = state !== initialTagStates.get(t.id)
                return (
                  <button
                    key={t.id}
                    type="button"
                    role="checkbox"
                    aria-checked={state === 'on' ? true : state === 'off' ? false : 'mixed'}
                    onClick={() => cycleTag(t.id)}
                    className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
                  >
                    <span
                      className={cn(
                        'flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border border-primary',
                        state === 'on' && 'bg-primary text-primary-foreground',
                      )}
                    >
                      {state === 'on' ? <Check className="h-3.5 w-3.5" /> : null}
                      {state === 'mixed' ? <Minus className="h-3.5 w-3.5" /> : null}
                    </span>
                    <span className="flex-1 truncate">{t.name}</span>
                    {changed ? (
                      <span className={cn('text-xs', state === 'off' ? 'text-expense' : 'text-income')}>
                        {state === 'on' ? 'add' : state === 'off' ? 'remove' : ''}
                      </span>
                    ) : state === 'mixed' ? (
                      <span className="text-xs text-muted-foreground">some</span>
                    ) : null}
                  </button>
                )
              })
            )}
          </div>
        </div>
      </div>

      <DialogFooter className="items-center gap-2 sm:justify-between">
        <span className="text-xs text-muted-foreground">{summary.length ? `Changes: ${summary.join(', ')}` : 'No changes yet'}</span>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={pending}>
            Cancel
          </Button>
          <Button onClick={apply} disabled={!hasChanges || pending || busy}>
            {pending ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : null}
            Apply
          </Button>
        </div>
      </DialogFooter>
    </>
  )
}
