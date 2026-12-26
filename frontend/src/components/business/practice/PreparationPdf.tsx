import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import type { Background, PreparationProfile } from './CustomerPreparation'

type PdfAction = 'preview' | 'download'

export default function PreparationPdf({ profile, background, trainingMode, prefetch = false, disabled = false, disabledReason = '' }: {
  profile: PreparationProfile
  background: Background | null
  trainingMode: string
  prefetch?: boolean
  disabled?: boolean
  disabledReason?: string
}) {
  const [url, setUrl] = useState('')
  const generatedFor = useRef<Background | null>(null)
  const cached = generatedFor.current === background ? url : ''
  const [busyAction, setBusyAction] = useState<PdfAction | null>(null)
  const [error, setError] = useState('')
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])

  useEffect(() => {
    if (!prefetch || disabled || cached) return
    const timer = setTimeout(() => {
      if (!request.current) void createPdf('background')
    }, 900)
    return () => clearTimeout(timer)
  }, [prefetch, disabled, cached, background])

  async function createPdf(action: PdfAction | 'background'): Promise<string> {
    if (disabled || busyAction) return ''
    const controller = new AbortController()
    request.current?.abort()
    request.current = controller
    if (action !== 'background') setBusyAction(action)
    setError('')
    try {
      const { data } = await axios.post<Blob>('/api/v1/practice/preparation/material.pdf',
        { profile, background: background || {}, training_mode: trainingMode },
        { responseType: 'blob', signal: controller.signal, timeout: 15000 })
      if (controller.signal.aborted) return ''
      const nextUrl = URL.createObjectURL(data)
      generatedFor.current = background
      setUrl(nextUrl)
      return nextUrl
    } catch {
      if (action !== 'background' && !controller.signal.aborted) setError('准备资料生成失败，请重试。')
      return ''
    } finally {
      if (!controller.signal.aborted) { request.current = null; setBusyAction(null) }
    }
  }

  async function previewPdf() {
    if (cached) {
      window.open(cached, '_blank', 'noopener,noreferrer')
      return
    }
    const previewWindow = window.open('', '_blank')
    const nextUrl = await createPdf('preview')
    if (!nextUrl) {
      previewWindow?.close()
      return
    }
    if (previewWindow) {
      previewWindow.location.href = nextUrl
    } else {
      setError('浏览器拦截了预览窗口，请再次点击“预览 PDF”。')
    }
  }

  async function downloadPdf() {
    const nextUrl = cached || await createPdf('download')
    if (!nextUrl) return
    const link = document.createElement('a')
    link.href = nextUrl
    link.download = '招生对练准备资料.pdf'
    document.body.appendChild(link)
    link.click()
    link.remove()
  }

  const unavailable = disabled || busyAction !== null


  return <div className="space-y-2 text-sm">
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={() => void previewPdf()}
        disabled={unavailable}
        title={disabled ? disabledReason : undefined}
        className="inline-flex min-w-[112px] items-center justify-center rounded-full border border-blue-300 bg-white px-4 py-2 text-center font-medium text-blue-700 shadow-sm transition hover:-translate-y-0.5 hover:border-blue-400 hover:bg-blue-50 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-blue-200/70 disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:translate-y-0 disabled:hover:border-blue-300 disabled:hover:bg-white disabled:hover:shadow-sm"
      >
        {busyAction === 'preview' ? '正在生成 PDF…' : cached ? '预览 PDF' : '生成 PDF'}
      </button>
      <button
        type="button"
        onClick={() => void downloadPdf()}
        disabled={unavailable}
        title={disabled ? disabledReason : undefined}
        className="inline-flex min-w-[112px] items-center justify-center rounded-full border border-blue-600 bg-blue-600 px-4 py-2 text-center font-medium text-white shadow-sm transition hover:-translate-y-0.5 hover:border-blue-700 hover:bg-blue-700 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-blue-300/70 disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:translate-y-0 disabled:hover:border-blue-600 disabled:hover:bg-blue-600 disabled:hover:shadow-sm"
      >
        {busyAction === 'download' ? '正在生成并下载…' : '下载 PDF'}
      </button>
    </div>

    {error && <p role="alert" className="text-amber-700">{error}</p>}
  </div>
}
