import type { Movie } from './api/types'

const genres: Record<string, string> = {
  Action: '动作',
  Adventure: '冒险',
  Animation: '动画',
  Children: '儿童',
  Comedy: '喜剧',
  Crime: '犯罪',
  Documentary: '纪录片',
  Drama: '剧情',
  Fantasy: '奇幻',
  'Film-Noir': '黑色电影',
  Horror: '恐怖',
  IMAX: 'IMAX',
  Musical: '音乐',
  Mystery: '悬疑',
  Romance: '爱情',
  'Sci-Fi': '科幻',
  Thriller: '惊悚',
  War: '战争',
  Western: '西部',
  '(no genres listed)': '未分类',
}

export const genreLabel = (value: string) => genres[value] || value

export const catalogYears: ReadonlyArray<{ label: string; min?: number; max?: number }> = [
  { label: '–1950', max: 1950 },
  { label: '1951–1960', min: 1951, max: 1960 },
  { label: '1961–1970', min: 1961, max: 1970 },
  { label: '1971–1980', min: 1971, max: 1980 },
  { label: '1981–1990', min: 1981, max: 1990 },
  { label: '1991–2000', min: 1991, max: 2000 },
  { label: '2001–2010', min: 2001, max: 2010 },
  { label: '2011–', min: 2011 },
  { label: '全部' },
]

const sentenceBreaks = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter(['zh-CN', 'en-US'], { granularity: 'sentence' }) : null

export function firstSentence(overview: string | null | undefined) {
  const text = overview?.trim().replace(/\s+/g, ' ')
  if (!text) return ''
  const first = sentenceBreaks?.segment(text)[Symbol.iterator]().next().value?.segment.trim()
    ?? text.match(/^[^。！？.!?]+[。！？.!?]+/u)?.[0] ?? text
  const chinese = /\p{Script=Han}/u.test(first)
  const limit = chinese ? 90 : 160
  if (first.length <= limit) return first
  const shortened = first.slice(0, limit)
  return (chinese ? shortened : shortened.replace(/\s+\S*$/, '')) + '…'
}

export function secondaryMovieTitle(movie: Movie) {
  const title = movie.title_en || movie.movielens_title
    .replace(/\s*\(\d{4}\)\s*$/, '')
    .replace(/^(.*), (The|An|A)$/, '$2 $1')
  return title === movie.title ? '' : title
}

export function backdropUrl(path: string | null | undefined, size: 'w780' | 'w1280' = 'w1280') {
  return path?.startsWith('/') && !path.startsWith('//') ? `https://image.tmdb.org/t/p/${size}${path}` : undefined
}

export function usablePoster(url: string | null | undefined, size?: 'w185' | 'w342') {
  if (!url) return undefined
  try {
    const parsed = new URL(url)
    if (parsed.protocol !== 'https:') return
    if (size && parsed.hostname === 'image.tmdb.org') {
      parsed.pathname = parsed.pathname.replace(/^\/t\/p\/(original|w\d+)\//, `/t/p/${size}/`)
      return parsed.href
    }
    return url
  } catch {
    return undefined
  }
}

const dateTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
})
export const formatDate = (date: string) => dateTime.format(new Date(date))
