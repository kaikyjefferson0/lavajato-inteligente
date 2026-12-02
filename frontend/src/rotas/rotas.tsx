import type { RouteObject } from 'react-router'
import { LayoutBase } from '@/components/layout/LayoutBase'
import { Inicio } from '@/paginas/Inicio'
import { Login } from '@/paginas/Login'
import { Cliente } from '@/paginas/Cliente'
import { Operador } from '@/paginas/Operador'
import { Perfil } from '@/paginas/Perfil'
import { Admin } from '@/paginas/Admin'
import { Acompanhar } from '@/paginas/Acompanhar'
import { NaoEncontrada } from '@/paginas/Telas'
import { TrocarSenha } from '@/paginas/TrocarSenha'
import { RotaProtegida } from '@/rotas/RotaProtegida'

/**
 * Rotas do front. RotaProtegida é só UX: a barreira real é a API (401/403).
 * O admin também entra em /operador (admin ⊇ operador).
 */
export const rotas: RouteObject[] = [
  {
    element: <LayoutBase />,
    children: [
      { index: true, element: <Inicio /> },
      { path: 'login', element: <Login /> },
      // Pública: o link chega pelo WhatsApp (a posse do token é a autorização).
      { path: 'acompanhar/:token', element: <Acompanhar /> },
      {
        path: 'cliente',
        element: (
          <RotaProtegida papeis={['cliente']}>
            <Cliente />
          </RotaProtegida>
        ),
      },
      {
        path: 'perfil',
        element: (
          <RotaProtegida papeis={['cliente']}>
            <Perfil />
          </RotaProtegida>
        ),
      },
      {
        path: 'operador',
        element: (
          <RotaProtegida papeis={['operador']}>
            <Operador />
          </RotaProtegida>
        ),
      },
      {
        path: 'admin',
        element: (
          <RotaProtegida papeis={['admin']}>
            <Admin />
          </RotaProtegida>
        ),
      },
      {
        path: 'trocar-senha',
        element: (
          <RotaProtegida papeis={['cliente', 'operador', 'admin']} telaDaTrocaDeSenha>
            <TrocarSenha />
          </RotaProtegida>
        ),
      },
      { path: '*', element: <NaoEncontrada /> },
    ],
  },
]
