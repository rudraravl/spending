import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle } from 'lucide-react'
import type { ImportPossibleDuplicate } from '@/api/imports'
import { deleteTransaction } from '@/api/transactions'
import { Button } from '@/components/ui/button'
import { fmtShortDate } from '@/lib/dates'
import { formatSignedUsd } from '@/lib/format'
import { invalidateTransactionData } from '@/queryKeys'

type Props = {
  duplicates: ImportPossibleDuplicate[]
  /** Called with the number of new copies removed, once every pair is decided. */
  onDone?: (removed: number) => void
}

/**
 * Rows just imported that match an earlier row (same amount and merchant, a few days
 * apart): usually the bank re-dating a charge between exports. Removing the new copy
 * keeps the earlier row with its category, tags and transfer links.
 */
export default function PossibleDuplicatesReview({ duplicates, onDone }: Props) {
  const queryClient = useQueryClient()
  const [decided, setDecided] = useState<Record<number, 'removed' | 'kept'>>({})

  const decide = (newId: number, outcome: 'removed' | 'kept') => {
    const next = { ...decided, [newId]: outcome }
    setDecided(next)
    if (duplicates.every((d) => next[d.new.id])) {
      onDone?.(Object.values(next).filter((v) => v === 'removed').length)
    }
  }

  const removeMutation = useMutation({
    mutationFn: (newId: number) => deleteTransaction(newId),
    onSuccess: (_res, newId) => {
      void invalidateTransactionData(queryClient)
      decide(newId, 'removed')
    },
  })

  const pending = duplicates.filter((d) => !decided[d.new.id])
  if (pending.length === 0) return null

  return (
    <div className="rounded-md border border-amber-500/40 bg-amber-500/5 p-3 space-y-3">
      <div className="flex items-start gap-2">
        <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-600" />
        <div className="space-y-1">
          <p className="text-sm font-medium">
            {pending.length === 1 ? '1 possible duplicate' : `${pending.length} possible duplicates`}
          </p>
          <p className="text-sm text-muted-foreground">
            These match a transaction you already had, a few days apart. Banks sometimes change a charge's date
            once it posts.
          </p>
        </div>
      </div>
      <ul className="space-y-2">
        {pending.map((d) => {
          const removing = removeMutation.isPending && removeMutation.variables === d.new.id
          return (
            <li key={d.new.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <div className="min-w-0">
                <p className="font-medium truncate">
                  {d.new.merchant} · <span className="tabular-nums">{formatSignedUsd(d.new.amount)}</span>
                </p>
                <p className="text-muted-foreground">
                  New {fmtShortDate(d.new.date)} · already had {fmtShortDate(d.existing.date)}
                </p>
              </div>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={removeMutation.isPending}
                  onClick={() => removeMutation.mutate(d.new.id)}
                >
                  {removing ? 'Removing…' : 'Remove new copy'}
                </Button>
                <Button size="sm" variant="ghost" disabled={removing} onClick={() => decide(d.new.id, 'kept')}>
                  Keep both
                </Button>
              </div>
            </li>
          )
        })}
      </ul>
      {removeMutation.error ? (
        <p className="text-sm text-destructive">Couldn't remove: {removeMutation.error.message}</p>
      ) : null}
    </div>
  )
}
