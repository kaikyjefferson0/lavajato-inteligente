import type { RouteObject } from 'react-router'
import { LayoutBase } from '@/components/layout/LayoutBase'
import { Inicio } from '@/paginas/Inicio'
import { Login } from '@/paginas/Login'
import { Admin, Cliente, NaoEncontrada, Operador } from '@/paginas/Telas'

/**
 * Rotas do front. A proteção por papel (RotaProtegida) entra no PR "autenticação e perfis";
 * ela é só UX: a barreira real é a API (401/403).
 */
export const rotas: RouteObject[] = [
  {
    element: <LayoutBase />,
    children: [
      { index: true, element: <Inicio /> },
      { path: 'login', element: <Login /> },
      { path: 'cliente', element: <Cliente /> },
      { path: 'operador', element: <Operador /> },
      { path: 'admin', element: <Admin /> },
      { path: '*', element: <NaoEncontrada /> },
    ],
  },
]
