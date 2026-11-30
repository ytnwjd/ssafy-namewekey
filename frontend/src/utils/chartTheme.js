import {
  ArcElement,
  BarElement,
  CategoryScale,
  Chart,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js'

Chart.register(
  LineElement,
  PointElement,
  BarElement,
  ArcElement,
  CategoryScale,
  LinearScale,
  Tooltip,
  Legend,
  Filler,
)

/** 차트 계열 색. 앞에서부터 순서대로 쓴다. */
export const CHART_COLORS = ['#707D4E', '#F8910C', '#B3C56E', '#FFCD2C', '#A85500', '#5A6540']

Chart.defaults.font.family = "'Pretendard Variable', Pretendard, sans-serif"
Chart.defaults.font.size = 12
Chart.defaults.color = '#6B6B5E' // --color-text-sub
Chart.defaults.borderColor = '#E6E3D3' // --color-border
Chart.defaults.plugins.legend.labels.usePointStyle = true
Chart.defaults.plugins.tooltip.backgroundColor = '#2B2B22'
Chart.defaults.maintainAspectRatio = false
