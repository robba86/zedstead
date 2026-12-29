// Box-selection status bar plus the bulk-delete action.

import { useEditor } from '../state/MapEditorProvider'

export default function SelectionBar() {
  const { selection, selectionCount } = useEditor()
  if (!selectionCount) return null

  return (
    <>
      <div className="me-selection-bar">
        <span>
          <strong>{selectionCount}</strong> points selected
        </span>
        <span className="me-selection-hint">
          Drag any selected marker to move all &middot; Shift+select to add &middot; Esc to
          deselect
        </span>
        <button type="button" className="me-selection-deselect" onClick={() => selection.clear()}>
          Deselect
        </button>
      </div>
      <div className="me-delete-bar">
        <button
          type="button"
          className="me-selection-delete"
          onClick={() => selection.deleteSelected()}
        >
          Delete selected
        </button>
      </div>
    </>
  )
}
