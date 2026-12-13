import socket

soc = socket.socket()
hostname = "localhost"
port = 65434

soc.bind((hostname, port))
soc.listen(5)

print("Waiting for client...")
conn, addr = soc.accept()
print("Device Connected")

while True:
    msg = conn.recv(1024).decode("utf-8")
    print("Client:", msg)

    if msg == "q":
        break

    msg = input("Server: ")
    conn.send(msg.encode("utf-8"))

    if msg == "q":
        break

conn.close()
soc.close()