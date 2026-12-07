import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import type { Background, PreparationProfile } from './CustomerPreparation'

export default function PreparationPdf({ profile, background, trainingMode }: {
  profile: PreparationProfile
  background: Background | null
  trainingMode: string
}) {
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])

  async function generate() {
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    try {
      const { data } = await axios.post<Blob>('/api/v1/practice/preparation/material.pdf',
        { profile, background: background || {}, training_mode: trainingMode },
        { responseType: 'blob', signal: controller.signal })
      if (!controller.signal.aborted) setUrl(URL.createObjectURL(data))
    } catch {
      if (!controller.signal.aborted) setError('准备资料生成失败，请重试。')
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return <div className="flex flex-wrap items-center gap-3 text-sm">
    {url ? <>
      <a href={url} target="_blank" rel="noreferrer" className="text-primary underline">预览准备资料 PDF</a>
      <a href={url} download="招生对练准备资料.pdf" className="text-primary underline">下载 PDF</a>
    </> : <button type="button" onClick={() => void generate()} disabled={busy} className="rounded border px-3 py-1.5 disabled:opacity-40">
      {busy ? '正在生成 PDF…' : '生成准备资料 PDF'}
    </button>}
    {error && <span role="alert" className="text-amber-700">{error}</span>}
  </div>
}
