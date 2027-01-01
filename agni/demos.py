"""Built-in demos (shown by `agni demo`, or when play.py runs with no file)."""

DEMOS = [
    ("space", '''# SPACE: units are built into the language
let moon = 384400 km
let trip = 3 day
let speed = moon / trip
print("Speed to the Moon:", speed to km/h)

let mass = 1200 kg
let gravity = 9.81 m/s^2
print("Lander weight:", mass * gravity to N)
print("Mars orbit radius:", 1.52 AU to km)

# The bug that destroyed NASA's Mars Climate Orbiter (1999): mixing units.
print("Adding distance and time...")
let oops = moon + trip
'''),
    ("crypto", '''# CRYPTO: exact maths, secrets and contracts
print("0.1 + 0.2 == 0.3 ?", 0.1 + 0.2 == 0.3)   # false in Python & JavaScript

secret let private_key = "sk_9f2a77c1"
print("My key is:", private_key)               # never leaks
print("Key fingerprint:", hash(private_key))

let balance = 100.50 coin

fn transfer(amount) requires amount > 0 coin and amount <= balance ensures result >= 0 coin {
    balance = balance - amount
    return balance
}

print("After sending 40.25:", transfer(40.25 coin))
print("Trying to send 999 coins...")
transfer(999 coin)
'''),
    ("ai", '''# AI: vectors, matrices and neural-net maths are built in
let inputs  = [0.5, 0.8, 0.2]
let weights = [0.4, -0.6, 0.9]
let z = inputs @ weights + 0.3       # @ is the dot product
print("Neuron output:", round(sigmoid(z), 4))
print("Softmax:", round(softmax([2.0, 1.0, 0.1]), 3))
print("Layer:", [[1, 2], [3, 4]] @ [10, 1])
print("ReLU:", relu([-2, 0, 3]))
'''),
]
