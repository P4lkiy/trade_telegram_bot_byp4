import {
  ChevronLeft,
  ChevronRight,
  LoaderCircle,
  Package,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { KeyboardEvent } from 'react'
import Lightbox from 'yet-another-react-lightbox'
import Zoom from 'yet-another-react-lightbox/plugins/zoom'
import 'yet-another-react-lightbox/styles.css'
import { useI18n } from '../lib/i18n'
import { setupTelegramBackButton } from '../lib/telegram'
import { ModalPortalContext } from '../lib/modal-context'

function keepFocusInside(event: KeyboardEvent<HTMLDivElement>) {
  if (event.key !== 'Tab') return
  const buttons = event.currentTarget.querySelectorAll<HTMLButtonElement>(
    'button:not([disabled])',
  )
  const first = buttons[0]
  const last = buttons[buttons.length - 1]
  if (!first || !last) return
  if (
    event.shiftKey &&
    (document.activeElement === first ||
      document.activeElement === event.currentTarget)
  ) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

export default function PhotoViewer({
  images,
  title,
  index,
  onClose,
  onIndexChange,
}: {
  images: string[]
  title: string
  index: number
  onClose: () => void
  onIndexChange: (index: number) => void
}) {
  const { t } = useI18n()
  const portalRoot = useContext(ModalPortalContext)
  const [activeIndex, setActiveIndex] = useState(index)
  const slides = useMemo(
    () =>
      images.map((src, position) => ({ src, alt: `${title} ${position + 1}` })),
    [images, title],
  )
  const close = useCallback(() => onClose(), [onClose])
  const reducedMotion = window.matchMedia(
    '(prefers-reduced-motion: reduce)',
  ).matches

  useEffect(() => setupTelegramBackButton(close), [close])

  return (
    <Lightbox
      open
      className="photo-viewer"
      close={close}
      slides={slides}
      index={index}
      plugins={[Zoom]}
      zoom={{ maxZoomPixelRatio: 3 }}
      carousel={{ finite: true, preload: 1, imageFit: 'contain' }}
      controller={{ aria: true }}
      portal={{
        root: portalRoot ?? undefined,
        container: { onKeyDown: keepFocusInside },
      }}
      animation={
        reducedMotion
          ? { fade: 0, swipe: 0, zoom: 0 }
          : { fade: 180, swipe: 250, zoom: 220 }
      }
      labels={{
        Close: t('close'),
        Next: t('nextPhoto'),
        Previous: t('previousPhoto'),
        'Zoom in': t('zoomIn'),
        'Zoom out': t('zoomOut'),
        Lightbox: t('productPhotos', { title }),
        'Photo gallery': t('productPhotos', { title }),
        '{index} of {total}': t('photoPosition', {
          current: '{index}',
          total: '{total}',
        }),
      }}
      on={{
        view: ({ index: nextIndex }) => {
          setActiveIndex(nextIndex)
          onIndexChange(nextIndex)
        },
      }}
      render={{
        iconPrev: () => <ChevronLeft size={24} />,
        iconNext: () => <ChevronRight size={24} />,
        iconClose: () => <X size={22} />,
        iconZoomIn: () => <ZoomIn size={22} />,
        iconZoomOut: () => <ZoomOut size={22} />,
        iconLoading: () => (
          <LoaderCircle
            className="spin"
            size={28}
            role="img"
            aria-label={t('loadingPhoto')}
          />
        ),
        iconError: () => (
          <span className="photo-viewer-image-error" role="status">
            <Package size={32} />
            <small>{t('imageUnavailable')}</small>
          </span>
        ),
        ...(images.length === 1
          ? { buttonPrev: () => null, buttonNext: () => null }
          : {}),
        controls: () => (
          <div className="photo-viewer-caption">
            <strong>{title}</strong>
            <span
              role="status"
              aria-label={t('photoPosition', {
                current: activeIndex + 1,
                total: images.length,
              })}
            >
              {activeIndex + 1} / {images.length}
            </span>
          </div>
        ),
      }}
    />
  )
}
