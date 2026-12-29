from llm import ask_llm

print("Welcome to Synaptrix AI")

prompt = input("Enter your request: ")

response = ask_llm(prompt)

print("\nSynaptrix AI Response:\n")
print(response)