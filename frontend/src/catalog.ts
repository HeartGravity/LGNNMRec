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

export function secondaryMovieTitle(movie: Movie) {
  const title = movie.title_en || movie.movielens_title
    .replace(/\s*\(\d{4}\)\s*$/, '')
    .replace(/^(.*), (The|An|A)$/, '$2 $1')
  return title === movie.title ? '' : title
}

export function backdropUrl(path: string | null | undefined) {
  return path?.startsWith('/') && !path.startsWith('//') ? `https://image.tmdb.org/t/p/w1280${path}` : undefined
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
