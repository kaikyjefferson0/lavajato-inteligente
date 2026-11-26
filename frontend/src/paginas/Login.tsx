import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

/** /login: abas Entrar e Criar conta. Os formulários chegam no PR "autenticação e perfis". */
export function Login() {
  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-md">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        Acesse sua conta
      </h1>
      <Tabs defaultValue="entrar" className="mt-6">
        <TabsList className="w-full">
          <TabsTrigger value="entrar">Entrar</TabsTrigger>
          <TabsTrigger value="criar">Criar conta</TabsTrigger>
        </TabsList>
        <TabsContent value="entrar">
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Entrar</CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              O formulário de e-mail e senha chega no PR “autenticação e perfis”.
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="criar">
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Criar conta</CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              Cadastro de cliente: nome, e-mail, celular, senha e aviso pelo WhatsApp.
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </section>
  )
}
