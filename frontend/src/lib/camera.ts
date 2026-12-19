import { useCallback, useEffect, useRef, useState } from 'react'

// Browser camera access (webcam, USB camera, Android/iPhone camera). Requires HTTPS (or localhost)
// and the user's permission. Works only while the page is open; background capture needs the
// Device Gateway or a native app.
export function cameraSupport(): string | null {
  if (!window.isSecureContext) return 'Camera access needs a secure (HTTPS) connection. Open the app over https:// or on localhost.'
  if (!navigator.mediaDevices?.getUserMedia) return 'This browser does not support camera access.'
  return null
}

export async function listVideoInputs(): Promise<MediaDeviceInfo[]> {
  if (!navigator.mediaDevices?.enumerateDevices) return []
  const all = await navigator.mediaDevices.enumerateDevices()
  return all.filter(d => d.kind === 'videoinput')
}

export function useCamera() {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const [active, setActive] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach(t => t.stop()); streamRef.current = null
    if (videoRef.current) videoRef.current.srcObject = null
    setActive(false)
  }, [])

  const start = useCallback(async (deviceId?: string, facing: 'environment' | 'user' = 'environment') => {
    const unsupported = cameraSupport(); if (unsupported) { setError(unsupported); return false }
    stop(); setError(null)
    try {
      const video: MediaTrackConstraints = deviceId ? { deviceId: { exact: deviceId } } : { facingMode: facing }
      const s = await navigator.mediaDevices.getUserMedia({ video: { ...video, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false })
      streamRef.current = s
      if (videoRef.current) { videoRef.current.srcObject = s; await videoRef.current.play().catch(() => {}) }
      setActive(true); return true
    } catch (e: any) {
      setError(e?.name === 'NotAllowedError' ? 'Camera permission was denied. Allow camera access in the browser settings and try again.'
        : e?.name === 'NotFoundError' || e?.name === 'OverconstrainedError' ? 'The selected camera was not found. Check it is plugged in.' : `Could not open camera: ${e?.message || e}`)
      return false
    }
  }, [stop])

  const capture = useCallback(async (maxSide = 1280, quality = 0.85): Promise<Blob | null> => {
    const v = videoRef.current; if (!v || !v.videoWidth) return null
    const s = Math.min(1, maxSide / Math.max(v.videoWidth, v.videoHeight))
    const c = document.createElement('canvas'); c.width = Math.round(v.videoWidth * s); c.height = Math.round(v.videoHeight * s)
    c.getContext('2d')!.drawImage(v, 0, 0, c.width, c.height)
    return new Promise(res => c.toBlob(b => res(b), 'image/jpeg', quality))
  }, [])

  useEffect(() => stop, [stop])
  return { videoRef, start, stop, capture, active, error }
}
