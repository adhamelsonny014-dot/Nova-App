import socket

soc = socket.socket()
hostname = "localhost"
port = 65434

soc.connect((hostname, port))
print("Connected to server")

while True:
    msg = input("Client: ")
    soc.send(msg.encode("utf-8"))

    if msg == "q":
        break

    msg = soc.recv(1024).decode("utf-8")
    print("Server:", msg)

    if msg == "q":
        break

soc.close()