#!/usr/bin/env python3
import datetime

print("Welcome to Deepcurrents!")
print("-" * 30)

name = input("Please enter your name: ")

today = datetime.date.today().strftime("%B %d, %Y")
print(f"\nHello, {name}! Thanks for using Deepcurrents.")
print(f"Today's date is {today}.")
