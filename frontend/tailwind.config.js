import preset, { content } from 'frappe-ui/tailwind'

export default {
  presets: [preset],
  content: [...content, './src/**/*.{vue,js}'],
  safelist: ['lucide-messages-square', 'lucide-workflow', 'lucide-settings-2'],
}
