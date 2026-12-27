b=open(r"build\sniffer_xiao.bin","rb").read()
print("edge mode in bin:", b"CRSF edge mode" in b, "size",len(b))
