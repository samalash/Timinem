const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');
const { MessageEmbed } = require('discord.js');


module.exports = {
	data: new SlashCommandBuilder()
		.setName('queue')
		.setDescription('Displays the song queue.'),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;

        const userIcon = interaction.user.avatarURL();
        const serverIcon = interaction.guild.iconURL();

        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        }else if(serverQueue().songs.length < 1){
                await interaction.reply({content:":x: There's nothing in queue.", ephemeral:false});
    
    
        }else{
            console.log('here1');
            const queueEmbed = new MessageEmbed()
            .setColor('#0099ff')
            .setTitle('Song Queue')
            .setAuthor({ name: interaction.guild.name, iconURL: serverIcon })
            
            .addFields(
                { name: '\u200B', value: '\u200B' },
                { name: 'Now playing:', value: "[" + serverQueue().songs[0].title + "](" + serverQueue().songs[0].url + "), requested by " + serverQueue().songs[0].member.name },
                { name: '\u200B', value: '\u200B' },
            )
            console.log('here2');
            for (i = 1; i <= 10; i++){
                if(serverQueue().songs[i]){
                    console.log('here3');
                    queueEmbed.addField('\u200B', i + ": [" + serverQueue().songs[i].title + "](" + serverQueue().songs[i].url + "), requested by " + serverQueue().songs[i].member.name);
                }else{
                    console.log('here4');
                    return;
                }
                
            }
            console.log('here5');
            queueEmbed.setTimestamp()
            queueEmbed.setFooter({ text: 'Page ' + '| Loop Mode: ' + serverQueue().loop});

            console.log('here6');
            interaction.reply({ embeds: [queueEmbed] });
            console.log('here7');
        }
            
        
        
		
	},
};