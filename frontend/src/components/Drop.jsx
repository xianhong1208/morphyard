/** A place to drop files, which also opens the file chooser. */
export default function Drop({ onFiles, big = false, disabled = false, children }) {
  return (
    <label className={big ? 'drop big' : 'drop'}>
      <input type="file" multiple className="hidden" disabled={disabled}
        onChange={(e) => { if (e.target.files.length) onFiles(e.target.files); e.target.value = '' }} />
      {children}
    </label>
  )
}
