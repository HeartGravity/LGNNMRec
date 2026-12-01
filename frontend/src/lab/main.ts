import { createApp } from 'vue'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '../styles.css'
import './lab.css'
import LabApp from './LabApp.vue'

const path = new URL(`${import.meta.env.BASE_URL}lab.html`, location.href).pathname
if (location.pathname !== path) history.replaceState(history.state, '', path + location.search + location.hash)

createApp(LabApp).mount('#lab')
