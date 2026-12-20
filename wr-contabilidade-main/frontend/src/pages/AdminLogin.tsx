import LoginScreen from "@/components/LoginScreen";

export default function AdminLogin() {
  return (
    <LoginScreen
      testPrefix="admin-login"
      title="Área do administrador"
      description="Acesso restrito. Entre com seu usuário e senha para gerenciar o conteúdo do site, os clientes e os chamados."
      endpoint="/auth/login"
      submitLabel="Entrar no painel"
      defaultNext="/wr/index.html?admin=1"
    />
  );
}
