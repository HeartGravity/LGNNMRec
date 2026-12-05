import { gsap } from 'gsap'
import type { Directive } from 'vue'

const motion = window.matchMedia('(prefers-reduced-motion: no-preference)')
const tweens = new WeakMap<HTMLElement, gsap.core.Timeline>()
let observer: IntersectionObserver | undefined

const animate: IntersectionObserverCallback = (entries, watching) => {
  entries.filter(entry => entry.isIntersecting).forEach(({ target }, index) => {
    watching.unobserve(target)
    if (!(target instanceof HTMLElement) || !motion.matches) return
    const timeline = gsap.timeline({ delay: Math.min(index, 3) * .045 })
    tweens.set(target, timeline)
    timeline.from(target, { opacity: 0, y: 9, duration: .33, ease: 'power2.out', clearProps: 'opacity,transform' })
    const fill = target.querySelector<HTMLElement>('.archive-meter__fill')
    if (fill) timeline.from(fill, { scaleX: 0, duration: .37, ease: 'power2.out', clearProps: 'transform' }, 0)
    const output = target.querySelector<HTMLElement>('[data-archive-percent]')
    if (!output) return
    const final = output.dataset.archivePercent
    const meter = { value: 0 }
    timeline.to(meter, {
      value: Number(final), duration: .37, ease: 'power2.out',
      onUpdate: () => { if (output.dataset.archivePercent === final) output.textContent = `${Math.round(meter.value)}%` },
    }, 0)
  })
}

export const vArchiveReveal: Directive<HTMLElement> = {
  mounted(element) {
    if (!motion.matches) return
    observer ??= new IntersectionObserver(animate, { threshold: .08 })
    observer.observe(element)
  },
  unmounted(element) {
    observer?.unobserve(element)
    tweens.get(element)?.kill()
    tweens.delete(element)
  },
}
