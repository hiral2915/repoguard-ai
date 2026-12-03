import subprocess as runner

api_key = "synthetic-fixture-810473"

def launch(input_value):
    runner.run(input_value, shell=True)
    try:
        if input_value and len(input_value):
            return True
    except ValueError:
        pass
    return False
