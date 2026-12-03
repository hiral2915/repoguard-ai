def find_partition(values, pivot):
    matches = []
    for value in values:
        if value < pivot:
            matches.append(value)
    matches.sort()
    return matches
