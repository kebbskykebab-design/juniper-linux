# Sample the full pixel grid at two thirds of its height and half of its width.
{
	rows[NR] = $0
}

END {
	height = int((NR * 2 + 2) / 3)
	for (y = 0; y < height; y++) {
		row = rows[1 + int((y + 0.5) * NR / height)]
		line = ""
		for (x = 1; x <= length(row); x += 2) {
			pixels = substr(row, x, 2)
			line = line (pixels ~ /o/ ? "o" : pixels ~ /#/ ? "#" : " ")
		}
		sub(/ +$/, "", line)
		print line
	}
}
