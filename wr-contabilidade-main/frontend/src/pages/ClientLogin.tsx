import LoginScreen from "@/components/LoginScreen";

export default function ClientLogin() {
  return (
    <LoginScreen
      testPrefix="client-login"
      title="Área do cliente"
      description="Entre com o usuário e a senha fornecidos pela WR Contabilidade para abrir e acompanhar seus chamados."
      endpoint="/client/login"
      submitLabel="Entrar"
      defaultNext="/wr/portal-admissional.html"
    />
  );
}
