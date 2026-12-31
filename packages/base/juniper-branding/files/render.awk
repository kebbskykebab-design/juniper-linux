# Render the same occupied cells with each reader's width-safe color syntax.
BEGIN {
    if (format == "pfetch") {
        # 1.11.0 strips only ESC[3Xm for width and applies bold itself.
        green = "\033[32m"; blue = "\033[34m"
    } else if (format == "neo") {
        green = "${c1}"; blue = "${c2}"
    } else {
        green = "$1"; blue = "$2"
    }
}
{
    gsub(/o/, blue "o" green)
    print green $0
}
