// The mod loot balance on the Mods page (plans/96, app/ops/loot_budget.py).
// BalanceDetails shows one balance: the loot points per usage and category,
// the change list with why, and the warnings. Auto configure's dialog and the
// Loot balance card both use it. BalanceOverrides are the dialog's per-mod
// override controls. LootBalanceCard holds the rebalance offer, the offers of
// Zedstead's types and the Undo of the last balance write. Every number and
// every rule comes from the server; this file only renders them.
import { useCallback, useEffect, useState } from 'react'
import { HiOutlineArrowUturnLeft, HiOutlineCheck, HiOutlineScale } from 'react-icons/hi2'
import { api } from '../api'
import { useWs } from '../ws'
import { useToast } from '../components/Toast.jsx'
import ConfirmModal from '../components/ConfirmModal.jsx'
import DataTable from '../components/DataTable.jsx'
import PanelNote from '../components/PanelNote.jsx'
import Select from '../components/Select.jsx'
import FormField from '../components/FormField.jsx'
import RangeField from '../components/RangeField.jsx'
import { Switch } from '../components/FlagSwitch.jsx'
import CodeArea from '../components/CodeArea.jsx'
import { formatWhen } from '../format.js'

// The capacity table's columns: one row per usage and category the mod uses.
const ROW_COLUMNS = [
  { key: 'label', label: 'Usage / category', className: 'cell-name' },
  { key: 'capacity', label: 'Loot points', help: 'How many items the map can hold at once in this usage and category.' },
  { key: 'vanilla', label: 'Vanilla', help: 'The nominal of the vanilla items that spawn here.' },
  { key: 'shipped', label: 'Shipped mods', help: "The nominal of mods that ship their own types, and of Zedstead's types. Never scaled." },
  { key: 'other_auto', label: 'Other auto', help: 'The nominal of the other Auto configure files.' },
  { key: 'before', label: 'Before', help: 'What this balance asks for before it scales.' },
  { key: 'after', label: 'After', help: 'What it asks for after it scales.' },
  { key: 'budget', label: 'Budget', help: 'The most the mods may ask for here, from the budget setting.' },
]

// One change: old and new nominal and min, and why.
const CHANGE_COLUMNS = [
  { key: 'name', label: 'Class', className: 'cell-name' },
  { key: 'file_id', label: 'File' },
  { key: 'nominal', label: 'Nominal', render: (c) => `${c.nominal_old} → ${c.nominal_new}` },
  { key: 'min', label: 'Min', render: (c) => `${c.min_old} → ${c.min_new}` },
  { key: 'reason', label: 'Why' },
]

// The one-line summary of the settings a balance used, in the words the
// Settings page shows (`labels`, from BalanceSettings.to_dict).
function settingsLine(s) {
  if (!s) return ''
  const l = (key) => s.labels?.[key] ?? s[key]
  return `Balance mode: ${l('mode')}. Budget: ${l('percent')}. What it may change: ${l('scope')}. Author's values: ${l('author_values')}.`
}

// The words the rarity question shows for each answer.
const RARITY_LABELS = { common: 'Common', uncommon: 'Uncommon', rare: 'Rare' }

// One mod whose saved override a rebalance used (`BalanceResult.overrides`):
// its name, its files and its settings, with a saved rarity or weights.
function overrideLine(o) {
  const shares = Object.entries(o.weights || {})
    .map(([c, w]) => `${c.charAt(0).toUpperCase() + c.slice(1)} ${Math.round(Number(w) * 100)} %`)
    .join(', ')
  const answer = o.rarity ? ` Rarity: ${RARITY_LABELS[o.rarity] ?? o.rarity}.` : shares ? ` Category shares: ${shares}.` : ''
  return `${o.mod} (${o.file_ids.join(', ')}): ${settingsLine(o.settings)}${answer}`
}

// One balance (`BalanceResult.to_dict()`): the table, the changes and the
// warnings. `ticked` and `onTick` show a tick box per edited file (the
// rebalance offer); without them the edited list is plain text.
export function BalanceDetails({ balance, ticked, onTick, rowsTitle = 'Loot points per usage and category' }) {
  if (!balance) return null
  if (balance.problem) {
    return <PanelNote warn>The loot budget was not checked: {balance.problem}.</PanelNote>
  }
  const rowKey = (r) => r.label
  const changeKey = (c) => `${c.file_id}:${c.name}`
  return (
    <div className="loot-balance">
      <PanelNote>{settingsLine(balance.settings)}</PanelNote>
      {balance.overrides?.length > 0 && (
        <div>
          <PanelNote>These mods use their own override instead:</PanelNote>
          {balance.overrides.map((o) => (
            <PanelNote key={o.mod}>{overrideLine(o)}</PanelNote>
          ))}
        </div>
      )}
      {balance.shipped_over?.length > 0 && (
        <p className="banner banner-warning">
          Shipped XML alone uses the budget, so Zedstead scales nothing of theirs:{' '}
          {balance.shipped_over.map((s) => `${s.label} (${s.mods.join(', ')}: ${Math.round(s.shipped)} of ${Math.round(s.budget)})`).join('; ')}.
        </p>
      )}
      {balance.over_budget?.length > 0 && (
        <p className="banner banner-warning">
          The author's own values stay over the budget: {balance.over_budget.map((o) => `${o.name} (nominal ${o.nominal})`).join(', ')}.
        </p>
      )}
      {balance.rows?.length > 0 && (
        <>
          <h3>{rowsTitle}</h3>
          <DataTable columns={ROW_COLUMNS} rows={balance.rows} rowKey={rowKey} />
          <h3>Changes</h3>
          <DataTable
            columns={CHANGE_COLUMNS}
            rows={balance.changes || []}
            rowKey={changeKey}
            emptyMessage="Nothing changes: every item fits the budget."
          />
        </>
      )}
      {balance.vanilla_raise?.length > 0 && (
        <>
          <h3>Vanilla items raised in balance-vanilla</h3>
          <DataTable columns={CHANGE_COLUMNS} rows={balance.vanilla_raise} rowKey={changeKey} />
        </>
      )}
      {balance.settings?.scope === 'report_only' && (balance.changes?.length > 0 || balance.vanilla_raise?.length > 0) && !balance.writes && (
        <PanelNote warn>The setting is report only: these are suggestions, and nothing of them is written.</PanelNote>
      )}
      {(() => {
        // Report-only files beside written ones: an override on either side.
        const files = (balance.report_only || []).filter((id) => balance.changes?.some((c) => c.file_id === id))
        return balance.writes && files.length > 0 ? (
          <PanelNote warn>These files are report only, so their changes are suggestions and are not written: {files.join(', ')}.</PanelNote>
        ) : null
      })()}
      {balance.edited?.length > 0 && (
        <div className="loot-balance-edited">
          <PanelNote>
            You edited these files after Zedstead wrote them, so they stay as they are{onTick ? ' unless you tick them' : ''}:
          </PanelNote>
          {onTick && (
            <PanelNote warn>
              A ticked file is written again from Zedstead's own values, scaled to the budget, so your edits in it are replaced. Undo last puts them back.
            </PanelNote>
          )}
          {onTick ? (
            balance.edited.map((id) => (
              <label key={id} className="loot-balance-tick">
                <input type="checkbox" checked={ticked?.includes(id) || false} onChange={() => onTick(id)} /> {id}
              </label>
            ))
          ) : (
            <PanelNote>{balance.edited.join(', ')}</PanelNote>
          )}
        </div>
      )}
      {balance.overlap_note && <PanelNote>{balance.overlap_note}</PanelNote>}
    </div>
  )
}

// A category weight as a slider: 0-100 % of the mod's share (loot_budget._clean_weights).
const WEIGHT_FIELD = { type: 'float', min: 0, max: 1 }
const WEIGHT_SCALE = { min: 0, max: 100, step: 5, tick: 10, factor: 100, unit: '%' }

// The Auto configure dialog's override controls (plans/96 Result 2). `preview`
// is the preview answer: `balance_fields` (the six settings from the
// registry), `instance_settings`, `stored_override` and `balance`. `request`
// holds the override, answers and save switch the preview was built with, and
// `onRequest(next)` builds the preview again with a changed request.
export function BalanceOverrides({ preview, request, onRequest }) {
  const pushToast = useToast()
  const [confirmReset, setConfirmReset] = useState(false)
  const fields = preview?.balance_fields || []
  if (!fields.length) return null
  const stored = Object.keys(preview.stored_override || {}).length > 0
  // Reset to Settings: remove the saved override (settings and answers), then
  // build the preview again from Settings.
  const reset = async () => {
    setConfirmReset(false)
    try {
      await api.del(`/api/mods/${encodeURIComponent(preview.mod)}/xml/auto-config/override`)
      onRequest({})
    } catch (err) {
      pushToast(err.message || 'Could not remove the override', 'error')
    }
  }
  const instance = preview.instance_settings || {}
  const override = request.override ?? preview.stored_override ?? {}
  const answers = request.answers || {}
  // The slider values: this run's, else the ones saved with the override.
  const weights = answers.weights || override.weights || {}
  const effective = preview.balance?.settings || instance
  const setOverride = (key, value) => {
    const next = { ...override }
    if (String(value) === String(instance[key])) delete next[key]
    else next[key] = value
    onRequest({ ...request, override: next })
  }
  const categories = [...new Set((preview.balance?.rows || []).filter((r) => r.before > 0).map((r) => r.key[1]))].filter(
    (c) => c && c !== '*',
  )
  return (
    <details className="loot-balance-overrides" open={Object.keys(override).length > 0}>
      <summary>Loot balance for this mod{Object.keys(override).length ? ' (override)' : ''}</summary>
      <PanelNote>The instance's values come from Settings, Mod loot balance. A value you change here is for this mod only.</PanelNote>
      <div className="loot-balance-fields">
        {fields.map((f) => (
          <FormField as="div" key={f.key} label={f.label}>
            <Select
              id={`loot-${f.key}`}
              className="text-input text-input-narrow"
              value={String(effective[f.key] ?? instance[f.key])}
              onChange={(v) => setOverride(f.key, v)}
              options={f.choices}
              optionHelp={f.choice_help}
              optionLabels={f.choice_labels}
              defaultHint={String(instance[f.key])}
              help={f.help}
            />
          </FormField>
        ))}
        {effective.questions === 'one_question' && (
          <FormField as="div" label="How common is this mod's loot?">
            <Select
              id="loot-rarity"
              className="text-input text-input-narrow"
              value={preview.rarity || preview.rarity_guess || 'common'}
              onChange={(v) => onRequest({ ...request, answers: { ...answers, rarity: v } })}
              options={Object.keys(preview.rarity_weights || { common: 1, uncommon: 0.5, rare: 0.2 })}
              optionLabels={RARITY_LABELS}
              defaultHint={preview.rarity_guess}
              help="The share of the budget the mod gets: common all of it, uncommon half, rare a fifth. The default is guessed from the mod's classes."
            />
          </FormField>
        )}
        {effective.questions === 'sliders' &&
          categories.map((c) => (
            <FormField as="div" key={c} label={c.charAt(0).toUpperCase() + c.slice(1)}>
              <RangeField
                field={WEIGHT_FIELD}
                scale={WEIGHT_SCALE}
                value={weights[c] ?? 1}
                edited
                onChange={(v) => {
                  const n = Number(v)
                  onRequest({ ...request, answers: { ...answers, weights: { ...weights, [c]: Number.isFinite(n) ? n : 1 } } })
                }}
                tooltip={`The share of the budget this mod's ${c} items get.`}
              />
            </FormField>
          ))}
      </div>
      <Switch
        checked={!!request.save_override}
        onChange={(on) => onRequest({ ...request, override, save_override: on })}
        help="Store these values and your answers for this mod, so its next Auto configure and every rebalance of it start from them. Off: they count for this run only."
      >
        Save as this mod's override
      </Switch>
      {stored && (
        <button className="btn btn-ghost" onClick={() => setConfirmReset(true)}>
          <HiOutlineArrowUturnLeft aria-hidden="true" />
          Reset to Settings
        </button>
      )}
      <ConfirmModal
        open={confirmReset}
        title="Reset to Settings?"
        message={`This removes the saved loot balance override of ${preview.mod}, its values and its saved answers. Its Auto configure and every rebalance then use Settings, Mod loot balance.`}
        confirmLabel="Reset to Settings"
        danger
        onConfirm={reset}
        onCancel={() => setConfirmReset(false)}
      />
    </details>
  )
}

// After a balance was written at once (`apply_and_notify`, `ask_each_run`):
// what changed and why, with Undo (plans/96 decision 6). `onClose(open)`:
// true opens the written file in Custom config.
export function BalanceNotice({ notice, onClose }) {
  const pushToast = useToast()
  if (!notice) return null
  async function undo() {
    try {
      const out = await api.post('/api/mods/loot-balance/undo', {})
      pushToast(`Undone: ${out.files.join(', ') || 'nothing to undo'}.`, 'success')
    } catch (err) {
      pushToast(err.message || 'Undo failed', 'error')
    }
    onClose(false)
  }
  return (
    <ConfirmModal open title={notice.title} message={notice.message} confirmLabel="Open the file" cancelLabel="Close" onConfirm={() => onClose(true)} onCancel={() => onClose(false)}>
      <div className="autoconfig-dialog">
        <BalanceDetails balance={notice.balance} />
        <button className="btn btn-ghost" onClick={undo}>
          <HiOutlineArrowUturnLeft aria-hidden="true" />
          Undo
        </button>
      </div>
    </ConfirmModal>
  )
}

// One offer of Zedstead's types (`mod_autoconfig.library_preview`).
function LibraryOffer({ offer, onAnswer }) {
  return (
    <div className="loot-balance-offer">
      <h3>Zedstead's types for {offer.mod}</h3>
      <PanelNote>
        {offer.mod} ships no types. Zedstead has a file for it, {offer.file_id}. Nothing is added until you press Add. Decline and it is not offered again.
      </PanelNote>
      {offer.problem ? (
        <PanelNote warn>The loot budget was not checked: {offer.problem}.</PanelNote>
      ) : (
        <DataTable columns={ROW_COLUMNS.filter((c) => c.key !== 'other_auto')} rows={offer.rows || []} rowKey={(r) => r.label} emptyMessage="No loot point matches these items." />
      )}
      {offer.xml && (
        <details>
          <summary>The file</summary>
          <CodeArea language="xml" value={offer.xml} onChange={() => {}} readOnly />
        </details>
      )}
      <div className="modal-actions">
        <button className="btn btn-ghost" onClick={() => onAnswer(offer, false)}>
          Decline
        </button>
        <button className="btn btn-primary" onClick={() => onAnswer(offer, true)}>
          Add
        </button>
      </div>
    </div>
  )
}

// The Mods page card (GET /api/mods/loot-balance): the rebalance offer after a
// mod was added, removed, enabled or disabled, the offers of Zedstead's types,
// and the Undo of the last balance write. Hidden while there is nothing.
// The card's first line: what a Rebalance would do now. When nothing would
// change but the Doctor warns (`over`), it says why: the files that ask for
// too much are ones the admin edited, which a rebalance leaves alone.
function offerText(offer, over) {
  if (offer.changes?.length || offer.vanilla_raise?.length) {
    return 'The shared budget changed for the Auto configure files. Rebalance writes the changes below. Nothing is written until you press it.'
  }
  if (over.length && offer.edited?.length) {
    return `Mods ask for more than the loot budget in ${over.join(', ')}. Rebalance leaves the files you edited alone, so it changes nothing until you tick one below.`
  }
  if (over.length) {
    return `Mods ask for more than the loot budget in ${over.join(', ')}. No Auto configure file can be rescaled to fix it.`
  }
  return 'Nothing needs a rebalance now. Tick an edited file below to see what a rebalance would change in it.'
}

export default function LootBalanceCard() {
  const pushToast = useToast()
  const [data, setData] = useState(null)
  const [ticked, setTicked] = useState([])
  const [busy, setBusy] = useState(false)

  // A tick builds the preview again with that file in it (GET ?ticked=).
  const load = useCallback(async (ticks = []) => {
    try {
      const query = ticks.length ? `?ticked=${encodeURIComponent(ticks.join(','))}` : ''
      setData(await api.get(`/api/mods/loot-balance${query}`))
    } catch {
      setData(null)
    }
  }, [])
  useEffect(() => {
    load(ticked)
  }, [load, ticked])
  useWs(
    useCallback(
      (msg) => {
        if (msg.type === 'mods_changed' || msg.type === 'configs_changed') load(ticked)
      },
      [load, ticked],
    ),
  )

  async function run(path, body, done) {
    setBusy(true)
    try {
      const out = await api.post(path, body)
      pushToast(done(out), 'success')
    } catch (err) {
      pushToast(err.message || 'Loot balance failed', 'error')
    }
    setBusy(false)
    // The effect above loads the card again when the ticks change. Without a
    // tick there is no change, so load here too.
    if (ticked.length) setTicked([])
    else load()
  }

  if (!data || (!data.offer && !data.problem && !data.library?.length && !data.undo)) return null
  const offer = data.offer
  const writes = offer && (offer.writes || ticked.length > 0)
  return (
    <div className="card" id="loot-balance">
      <div className="page-header">
        <h2>
          <HiOutlineScale aria-hidden="true" /> Loot balance
        </h2>
        <div className="action-bar">
          {data.undo && (
            <button
              className="btn btn-ghost"
              disabled={busy}
              onClick={() => run('/api/mods/loot-balance/undo', {}, (out) => `Undone: ${out.files.join(', ')}.`)}
            >
              <HiOutlineArrowUturnLeft aria-hidden="true" />
              Undo last
            </button>
          )}
          {offer && (
            <button
              className="btn btn-primary"
              disabled={busy || !writes}
              onClick={() =>
                run('/api/mods/loot-balance/apply', { ticked }, (out) => `Rebalanced ${(out.written || []).length} file(s).`)
              }
            >
              <HiOutlineCheck aria-hidden="true" />
              Rebalance
            </button>
          )}
        </div>
      </div>
      {data.undo && (
        <PanelNote>
          Last balance write {formatWhen(data.undo.at * 1000)}: {data.undo.summary}
        </PanelNote>
      )}
      {data.problem && <PanelNote warn>The rebalance was not checked: {data.problem}.</PanelNote>}
      {offer && (
        <>
          <PanelNote>
            {offerText(offer, data.over || [])}
          </PanelNote>
          <BalanceDetails
            balance={{ ...offer, edited: [...new Set([...(offer.edited || []), ...ticked])] }}
            ticked={ticked}
            onTick={(id) => setTicked((t) => (t.includes(id) ? t.filter((x) => x !== id) : [...t, id]))}
          />
        </>
      )}
      {data.library?.map((o) => (
        <LibraryOffer
          key={o.workshop_id}
          offer={o}
          onAnswer={(item, accept) =>
            run('/api/mods/loot-balance/library', { workshop_id: item.workshop_id, accept }, (out) =>
              accept ? `Added ${out.file_id}${out.applied ? ' and put it into the mission' : ''}.` : `Declined Zedstead's types for ${item.mod}.`,
            )
          }
        />
      ))}
    </div>
  )
}
