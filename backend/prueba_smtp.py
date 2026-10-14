import smtplib
from email.message import EmailMessage

correo = "agueroangeldavid0@gmail.com"
password = "gumdmejpjtxhnkpt"  # Reemplaza con tu contraseña de aplicación generada

msg = EmailMessage()
msg.set_content("Prueba de red SMTP directa.")
msg["Subject"] = "Diagnostico de Red - Backend"
msg["From"] = correo
msg["To"] = correo

try:
    print("1. Conectando a smtp.gmail.com en el puerto 587...")
    server = smtplib.SMTP("smtp.gmail.com", 587, timeout=15)
    server.set_debuglevel(1)  # Esto imprimirá la comunicación exacta con Google
    
    print("2. Iniciando encriptación STARTTLS...")
    server.ehlo()
    server.starttls()
    server.ehlo()
    
    print("3. Autenticando usuario...")
    server.login(correo, password)
    
    print("4. Enviando el mensaje...")
    server.send_message(msg)
    server.quit()
    
    print("\n¡ÉXITO ABSOLUTO! El correo fue entregado a Google.")
except Exception as e:
    print(f"\nFALLO CRÍTICO: {e}")