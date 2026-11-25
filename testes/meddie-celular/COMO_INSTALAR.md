# Instalar a Meddie no Galaxy S23

Você vai precisar de 2 arquivos, ambos nesta pasta:
- `apk\Meddie-0.1.0.apk` (o app)
- `fase0\modelo\qwen3.5-4b-q4_k_m.gguf` (o modelo, 2,5 GB)

## 1. Copiar para o celular
1. Ligue o S23 no PC pelo cabo USB. No celular, escolha **Transferir arquivos**.
2. No Explorador do Windows, abra *Galaxy S23 > Armazenamento interno > Download*.
3. Copie os dois arquivos para lá.

## 2. Instalar o app
1. No celular, abra **Meus Arquivos > Downloads** e toque em `Meddie-0.1.0.apk`.
2. O Android vai pedir para permitir instalar apps do Meus Arquivos: **Configurações > Permitir desta fonte**, e volte.
3. **Instalar**. Se o Play Protect avisar ("app desconhecido"), toque em **Mais detalhes > Instalar assim mesmo**. O aviso aparece porque o app não veio da loja.

## 3. Primeira abertura
1. Abra a Meddie e toque em **Escolher o modelo**. Selecione `qwen3.5-4b-q4_k_m.gguf` em Downloads.
2. Ela copia o arquivo para dentro do app (1 a 2 min) e carrega. Depois disso, pode apagar o `.gguf` e o `.apk` de Downloads.
3. Na primeira vez ela lê a persona e grava em disco. Nas próximas, a persona vem do disco.

## 4. Ligar as integrações
- **Notificações**: sino no topo > **Dar acesso às notificações** > ative a Meddie.
  Se aparecer **"Configuração restrita"**: Configurações > Apps > Meddie > três pontos no canto de cima > **Permitir configurações restritas**, e repita.
- **Botão rápido**: puxe a barra de notificações duas vezes > lápis (editar) > arraste **Meddie** para os botões.
- **Compartilhar**: em qualquer app, selecione um texto > Compartilhar > Meddie.
- **Bateria** (recomendado): Configurações > Bateria > Limites de uso em segundo plano > **Apps nunca em suspensão** > adicionar Meddie.

## 5. O que anotar para mim (a medição)
Abaixo de cada resposta aparece, por exemplo: `leu 31 tok em 0,9 s · 1º token 1,0 s · 120 tok a 9,8 tok/s`.

Por favor, me mande:
1. A linha de status na primeira abertura ("Carga X s · preparo Y s (persona lida: ...)").
2. O mesmo depois de fechar e reabrir o app (deve dizer "conversa do disco" ou "persona do disco").
3. Os tempos de 6 respostas seguidas pedindo textos longos (para ver se ela desacelera ao esquentar).
4. Em Ajustes, teste threads 4, 5 e 6 e diga qual deu mais tok/s.

Se der erro, mande um print da tela.
