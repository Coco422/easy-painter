import { computed } from 'vue'
import { darkTheme, type GlobalThemeOverrides } from 'naive-ui'
import { themeState } from '@/lib/theme'

export const naiveTheme = computed(() => (themeState.current === 'dark' ? darkTheme : null))

export const naiveThemeOverrides = computed<GlobalThemeOverrides>(() => {
  const dark = themeState.current === 'dark'
  return {
    Button: {
      colorPrimary: dark ? '#ddb05b' : '#b88323',
      colorHoverPrimary: dark ? '#e8c173' : '#a1711a',
      colorPressedPrimary: dark ? '#c8973f' : '#8d6114',
      colorFocusPrimary: dark ? '#e8c173' : '#a1711a',
      textColorPrimary: dark ? '#1b1409' : '#ffffff',
      textColorHoverPrimary: dark ? '#1b1409' : '#ffffff',
      textColorPressedPrimary: dark ? '#1b1409' : '#ffffff',
      textColorFocusPrimary: dark ? '#1b1409' : '#ffffff',
    },
    common: {
      primaryColor: dark ? '#ddb05b' : '#b88323',
      primaryColorHover: dark ? '#e8c173' : '#a1711a',
      primaryColorPressed: dark ? '#c8973f' : '#8d6114',
      primaryColorSuppl: dark ? '#ddb05b' : '#b88323',
      bodyColor: dark ? '#0f0d0b' : '#f8f5ee',
      cardColor: dark ? '#171512' : '#ffffff',
      modalColor: dark ? '#171512' : '#ffffff',
      popoverColor: dark ? '#1c1915' : '#ffffff',
      tableColor: dark ? '#171512' : '#ffffff',
      inputColor: dark ? '#141210' : '#faf8f3',
      hoverColor: dark ? '#2b2722' : '#eae3d6',
      borderColor: dark ? 'rgba(240, 226, 200, 0.09)' : 'rgba(44, 35, 22, 0.09)',
      dividerColor: dark ? 'rgba(240, 226, 200, 0.09)' : 'rgba(44, 35, 22, 0.09)',
      textColorBase: dark ? '#f5f0e6' : '#221c13',
      textColor1: dark ? '#f5f0e6' : '#221c13',
      textColor2: dark ? '#b0a695' : '#685c4b',
      textColor3: dark ? '#7a7062' : '#948673',
      borderRadius: '9px',
      borderRadiusSmall: '7px',
      fontFamily: 'var(--font-body)',
      fontFamilyMono: 'var(--font-mono)',
      boxShadow1: dark ? '0 2px 10px rgba(0, 0, 0, 0.38)' : '0 2px 8px rgba(72, 54, 24, 0.06)',
      boxShadow2: dark ? '0 14px 36px rgba(0, 0, 0, 0.5)' : '0 12px 32px rgba(72, 54, 24, 0.1)',
      cubicBezierEaseInOut: 'cubic-bezier(0.22, 1, 0.36, 1)',
    },
  }
})
