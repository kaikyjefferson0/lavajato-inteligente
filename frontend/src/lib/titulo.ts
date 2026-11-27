import { useEffect } from 'react'

const MARCA = 'lavajato inteligente'

/** Título da aba do navegador por tela ("Crie sua nova senha · lavajato inteligente"). */
export function useTituloDaPagina(titulo: string) {
  useEffect(() => {
    document.title = `${titulo} · ${MARCA}`
  }, [titulo])
}
